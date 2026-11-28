param(
    [ValidateSet('deepseek', 'kimi', 'both')]
    [string]$Provider = 'both',
    [Parameter(Mandatory = $true, ParameterSetName = 'LegacyEngine')]
    [string]$KnowledgeRoot,
    [Parameter(Mandatory = $true, ParameterSetName = 'PackagedEngine')]
    [string]$KnowledgeDataRoot,
    [Parameter(Mandatory = $true, ParameterSetName = 'AccessOnly')]
    [switch]$CheckKimiAccessOnly,
    [switch]$LocalDirectoryIntake,
    [switch]$RestartCurrentRun,
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')]
    [string]$RunName = 'api-models',
    [ValidateRange(1024, 65535)]
    [int]$Port = 18894,
    [ValidateRange(1024, 65535)]
    [int]$FhirPort = 18895
)
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$RunDir = Join-Path $ProjectRoot ('work\runs\' + $RunName)

function Get-OwnedLaunch {
    $ReceiptPath = Join-Path $RunDir 'launch.json'
    foreach ($Item in @((Join-Path $ProjectRoot 'work'), (Join-Path $ProjectRoot 'work\runs'), $RunDir, $ReceiptPath)) {
        $Info = Get-Item -LiteralPath $Item -ErrorAction Stop
        if ($Info.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw 'This instance uses a redirected receipt path; close its own launcher manually.'
        }
    }
    if ($Info.PSIsContainer -or $Info.Length -gt 16384) { throw 'Invalid run receipt.' }
    $Receipt = Get-Content -LiteralPath $ReceiptPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($Receipt.url -ne "http://127.0.0.1:$Port/" -or $Receipt.fhir_port -ne $FhirPort -or
        $Receipt.run -ne $RunDir -or $Receipt.clinical_root -ne (Join-Path $ProjectRoot 'clinical') -or
        $Receipt.restart_id -cnotmatch '^[a-f0-9]{32}$' -or [int]$Receipt.launcher_pid -le 0 -or
        @($Receipt.owned_pids).Count -ne 2) {
        throw 'This instance has no matching cooperative restart receipt. Close only its own launcher manually.'
    }
    $Listeners = @(Get-NetTCPConnection -LocalPort $Port,$FhirPort -State Listen -ErrorAction SilentlyContinue)
    if ($Listeners.Count -ne 2 -or @($Listeners.LocalPort | Select-Object -Unique).Count -ne 2) {
        throw 'Both registered loopback services must be active before restart.'
    }
    $ServiceRoots = @()
    foreach ($Listener in $Listeners) {
        if ($Listener.LocalAddress -ne '127.0.0.1') { throw 'A selected port has an unexpected listener.' }
        $Service = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $Listener.OwningProcess) -Property ProcessId,ParentProcessId
        if ($Receipt.owned_pids -notcontains $Service.ProcessId -and $Receipt.owned_pids -contains $Service.ParentProcessId) {
            $Service = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $Service.ParentProcessId) -Property ProcessId,ParentProcessId
        }
        if (-not $Service -or $Receipt.owned_pids -notcontains $Service.ProcessId -or
            $Service.ParentProcessId -ne $Receipt.launcher_pid -or $ServiceRoots -contains $Service.ProcessId) {
            throw 'A selected port is outside the registered launcher process tree.'
        }
        $ServiceRoots += $Service.ProcessId
    }
    $Receipt | Add-Member -NotePropertyName Orphaned -NotePropertyValue (-not (Get-Process -Id $Receipt.launcher_pid -ErrorAction SilentlyContinue))
    $Receipt | Add-Member -NotePropertyName WrittenUtc -NotePropertyValue $Info.LastWriteTimeUtc
    return $Receipt
}

function Confirm-OrphanedRun($Initial, [switch]$Release) {
    # Pin the verified processes while the same byte-range lock as start.py
    # excludes another launcher. Terminate only the two verified listeners.
    $LockPath = Join-Path $RunDir 'instance.lock'
    $Info = Get-Item -LiteralPath $LockPath -ErrorAction Stop
    if ($Info.PSIsContainer -or $Info.Length -ne 1 -or ($Info.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Invalid run lock.' }
    $Lock = [IO.File]::Open($LockPath, [IO.FileMode]::Open, [IO.FileAccess]::ReadWrite, [IO.FileShare]::ReadWrite)
    $Handles = @()
    $Children = @()
    try {
        $Lock.Lock(0,1)
        $Generation = Get-OwnedLaunch
        if (-not $Generation.Orphaned -or $Generation.restart_id -cne $Initial.restart_id -or
            $Generation.launcher_pid -ne $Initial.launcher_pid -or $Generation.WrittenUtc -ne $Initial.WrittenUtc -or
            $Generation.python -ne $Python -or ($Generation.owned_pids -join ',') -ne ($Initial.owned_pids -join ',')) {
            throw 'The orphaned instance has changed. Existing services are preserved.'
        }
        $BasePython = & $Python -I -S -c 'import sys; print(sys._base_executable)'
        if ($LASTEXITCODE -ne 0 -or -not [IO.Path]::IsPathRooted($BasePython)) { throw 'Cannot identify the venv base interpreter.' }
        $Roles = @(
            @{Port=$FhirPort; Module='synthetic_fhir:app'; Root=$Generation.owned_pids[0]},
            @{Port=$Port; Module='server:app'; Root=$Generation.owned_pids[1]}
        )
        foreach ($Role in $Roles) {
            $Listener = @(Get-NetTCPConnection -State Listen -LocalPort $Role.Port -ErrorAction Stop)
            if ($Listener.Count -ne 1 -or $Listener[0].LocalAddress -ne '127.0.0.1') {
                throw 'Unexpected orphan service topology.'
            }
            $Tail = ' -m uvicorn ' + $Role.Module + ' --host 127.0.0.1 --port ' + $Role.Port + ' --no-access-log'
            $AllowedCommand = @(($Python + $Tail), ('"' + $Python + '"' + $Tail))
            $Wrapper = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $Role.Root)
            $Worker = Get-CimInstance Win32_Process -Filter ('ProcessId=' + $Listener[0].OwningProcess)
            # CREATE_NO_WINDOW may attach one system console host to a venv wrapper.
            $Others = @(Get-CimInstance Win32_Process -Filter ('ParentProcessId=' + $Role.Root + ' AND ProcessId<>' + $Listener[0].OwningProcess) -Property ExecutablePath,CreationDate)
            $ConsolePath = Join-Path ([Environment]::SystemDirectory) 'conhost.exe'
            if ($Others.Count -gt 1 -or ($Others.Count -eq 1 -and
                ($Others[0].ExecutablePath -ne $ConsolePath -or $Others[0].CreationDate -lt $Wrapper.CreationDate -or
                 $Others[0].CreationDate.ToUniversalTime() -gt $Generation.WrittenUtc))) {
                throw 'Unexpected auxiliary orphan service process.'
            }
            if ($Wrapper.ParentProcessId -ne $Generation.launcher_pid -or $Wrapper.ExecutablePath -ne $Python -or
                $Worker.ParentProcessId -ne $Role.Root -or $Worker.ExecutablePath -ne $BasePython -or $Worker.CreationDate -lt $Wrapper.CreationDate) {
                throw 'Orphan service executables or ancestry differ from the registered run.'
            }
            foreach ($Service in @($Wrapper, $Worker)) {
                $Proc = [Diagnostics.Process]::GetProcessById($Service.ProcessId)
                $Handles += $Proc
                $null = $Proc.Handle
                $Started = $Proc.StartTime.ToUniversalTime()
                $AgeAtReceipt = $Generation.WrittenUtc - $Started
                # demo.start waits at most 25 seconds for each of its two services.
                if ($Proc.HasExited -or $AllowedCommand -notcontains $Service.CommandLine -or
                    [Math]::Abs(($Started - $Service.CreationDate.ToUniversalTime()).TotalMilliseconds) -gt 1 -or
                    $AgeAtReceipt.TotalSeconds -lt 0 -or $AgeAtReceipt.TotalSeconds -gt 60) {
                    throw 'Service command or creation time differs from the registered run.'
                }
            }
            $Children += $Proc
        }
        if ($Release) {
            foreach ($Child in $Children) { if (-not $Child.HasExited) { $Child.Kill() } }
            foreach ($Proc in $Handles) {
                if (-not $Proc.WaitForExit(8000)) { throw 'An orphan service did not exit.' }
            }
            if (Get-NetTCPConnection -State Listen -LocalPort $Port,$FhirPort -ErrorAction SilentlyContinue) {
                throw 'A selected port is occupied. Restart halted.'
            }
        }
    } finally {
        $Lock.Dispose()
        foreach ($Proc in $Handles) { $Proc.Dispose() }
    }
}

function Request-OwnedRestart($Initial) {
    $Current = Get-OwnedLaunch
    if ($Current.restart_id -cne $Initial.restart_id -or $Current.launcher_pid -ne $Initial.launcher_pid -or
        $Current.Orphaned -ne $Initial.Orphaned) {
        throw 'The instance changed during credential entry. Start the operation again.'
    }
    if ($Current.Orphaned) { Confirm-OrphanedRun $Initial -Release; return }
    $Marker = Join-Path $RunDir ('restart.' + $Current.restart_id + '.request')
    try {
        $Stream = [IO.File]::Open($Marker, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
        $Stream.Dispose()
    } catch [IO.IOException] {
        $Existing = Get-Item -LiteralPath $Marker -ErrorAction Stop
        if ($Existing.PSIsContainer -or ($Existing.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $Existing.Length -ne 0) { throw }
    }
    $Deadline = [DateTime]::UtcNow.AddSeconds(45)
    do {
        if (-not (Get-Process -Id $Current.launcher_pid -ErrorAction SilentlyContinue)) {
            if (Get-NetTCPConnection -LocalPort $Port,$FhirPort -State Listen -ErrorAction SilentlyContinue) {
                throw 'The registered launcher stopped but a selected port is occupied.'
            }
            return
        }
        Start-Sleep -Milliseconds 250
    } while ([DateTime]::UtcNow -lt $Deadline)
    throw 'Timed out waiting for the registered launcher to release its ports.'
}

if (-not (Test-Path -LiteralPath $Python)) { throw 'Install the locked Python environment first.' }
if ($Port -eq $FhirPort) { throw 'The two services require distinct ports.' }
if ($RestartCurrentRun -and ($CheckKimiAccessOnly -or $Provider -eq 'deepseek')) { throw 'Cooperative restart requires a Kimi launch.' }
if ($CheckKimiAccessOnly) {
    $Provider = 'kimi'
} elseif ($PSCmdlet.ParameterSetName -eq 'PackagedEngine') {
    if (-not (Test-Path -LiteralPath (Join-Path $KnowledgeDataRoot 'data\corpus.json') -PathType Leaf)) {
        throw 'A validated local knowledge data directory is required.'
    }
    $KnowledgeArgs = @('--knowledge-data-root', $KnowledgeDataRoot)
} else {
    if (-not (Test-Path -LiteralPath (Join-Path $KnowledgeRoot 'app\extractive.py') -PathType Leaf)) {
        throw 'A validated local knowledge project is required.'
    }
    $KnowledgeArgs = @('--knowledge-root', $KnowledgeRoot)
}
if ($RestartCurrentRun) {
    $InitialLaunch = Get-OwnedLaunch
    if ($InitialLaunch.Orphaned) { Confirm-OrphanedRun $InitialLaunch }
} elseif (-not $CheckKimiAccessOnly) {
    foreach ($ListenPort in @($Port, $FhirPort)) {
        if (Get-NetTCPConnection -LocalPort $ListenPort -State Listen -ErrorAction SilentlyContinue) {
            throw 'A selected port is already in use. Close only its own launcher or choose separate ports.'
        }
    }
}
$Providers = if ($Provider -eq 'both') { @('kimi', 'deepseek') } else { @($Provider) }
Push-Location -LiteralPath $ProjectRoot
try {
    foreach ($Selected in $Providers) {
        if (-not $CheckKimiAccessOnly) {
            $Binding = & $Python -B scripts/check_kimi.py --provider $Selected --binding-status | ConvertFrom-Json
            if ($LASTEXITCODE -ne 0 -or $Binding.status -notin @('bound', 'unbound')) {
                throw 'The Windows workbench credential store is unavailable.'
            }
            if ($Binding.status -eq 'unbound') {
                $Adoption = & $Python -B scripts/check_kimi.py --provider $Selected --bind-current | ConvertFrom-Json
                if ($LASTEXITCODE -ne 0) {
                    if ($Adoption.reason -notin @('api_key_missing', 'invalid_key_format', 'api_authentication_failed',
                                                  'api_model_unavailable', 'api_permission_denied')) {
                        throw ($Selected + ' binding could not be checked: ' + $Adoption.reason)
                    }
                    Write-Host ('One-time ' + $Selected + ' setup for this Windows user and computer.')
                    & $Python -B scripts/check_kimi.py --provider $Selected --bind-interactive
                    if ($LASTEXITCODE -ne 0) { throw ($Selected + ' binding was not completed. The current instance is preserved.') }
                }
            }
        }
        & $Python -B scripts/check_kimi.py --provider $Selected --check-access
        if ($LASTEXITCODE -ne 0) { throw ($Selected + ' access check failed. Check the binding and model access in the workbench.') }
    }
    if ($CheckKimiAccessOnly) { return }
    if ($RestartCurrentRun) { Request-OwnedRestart $InitialLaunch }
    if ($LocalDirectoryIntake) { $KnowledgeArgs += '--local-directory-intake' }
    & $Python -B scripts/start.py --knowledge-mode fulltext @KnowledgeArgs --run-name $RunName --port $Port --fhir-port $FhirPort
    if ($LASTEXITCODE -ne 0) { throw 'Workbench startup failed. Existing data is preserved.' }
}
finally {
    Pop-Location
}
