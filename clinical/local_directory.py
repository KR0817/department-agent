"""Session-bound selections of local outpatient documents. Source paths stay in memory."""
import ipaddress
import os
import re
import secrets
import stat
import threading
import time
from collections import OrderedDict
from pathlib import Path, PureWindowsPath

from fastapi import HTTPException


MAX_FILES = 300
MAX_ENTRIES = 8000
MAX_BYTES = 10_000_000
LIFETIME = 15 * 60
SUFFIXES = {'.txt', '.png', '.jpg', '.jpeg'}
PRIVATE_NAMES = {'appdata', 'application data', 'windows', 'program files', 'program files (x86)',
                 'programdata', 'system volume information', 'recovery', 'codexstate', 'windows.old',
                 'etc', 'proc', 'sys', 'dev', 'root', 'boot', 'keychains', 'library', 'node_modules'}
PRIVATE_WORDS = re.compile(r'credentials?|password|passwd|secret|token|private[ _.-]?key|api[ _.-]?key|'
                           r'identity[ _.-]?key|id_(?:rsa|dsa|ecdsa|ed25519)|\u5bc6\u94a5|\u5bc6\u7801|\u51ed\u636e', re.I)
SKIP_ATTRIBUTES = stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_SYSTEM | stat.FILE_ATTRIBUTE_HIDDEN
_listings = OrderedDict()
_lock = threading.Lock()


def local_peer(request):
    if not request.client or any(key == 'forwarded' or key == 'via' or key.startswith('x-forwarded-')
                                 for key in request.headers):
        return False
    try:
        return ipaddress.ip_address(request.client.host).is_loopback
    except ValueError:
        return False


def protected_name(name):
    if os.name == 'nt':
        reserved = os.path.isreserved(name) if hasattr(os.path, 'isreserved') else PureWindowsPath(name).is_reserved()
        if reserved or name.endswith((' ', '.')) or ':' in name:
            return True
    return not name.isprintable() or name.startswith(('.', '$')) or name.casefold() in PRIVATE_NAMES or PRIVATE_WORDS.search(name)


def permitted_info(path, blocked):
    if protected_name(path.name) or any(path.is_relative_to(folder) for folder in blocked):
        raise PermissionError
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & SKIP_ATTRIBUTES:
        raise PermissionError
    return info


def validate_root(raw, blocked):
    if not raw.isprintable() or raw.startswith(('//', '\\\\')) or '..' in Path(raw).parts:
        raise PermissionError
    root = Path(raw)
    if not root.is_absolute() or root == Path(root.anchor) or root in (Path.home(), Path.home().parent):
        raise PermissionError
    if os.name == 'nt':
        import ctypes
        if not re.fullmatch('[a-zA-Z]:', root.drive) or ctypes.windll.kernel32.GetDriveTypeW(root.anchor) not in (2, 3):
            raise PermissionError
    for parent in reversed(root.parents):
        if parent != Path(root.anchor):
            permitted_info(parent, blocked)
    if not stat.S_ISDIR(permitted_info(root, blocked).st_mode):
        raise NotADirectoryError
    # A DOS short name or substituted drive must not alias an excluded location.
    if os.name == 'nt' and root.resolve(strict=True) != root:
        raise PermissionError
    return root


def file_identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def eligible(info):
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_ino and 0 < info.st_size <= MAX_BYTES


def scan(root, blocked):
    files, pending, visited = {}, [root], 0
    while pending:
        directory = pending.pop()
        try:
            validate_root(str(directory), blocked)
            with os.scandir(directory) as entries:
                for entry in entries:
                    visited += 1
                    if visited > MAX_ENTRIES or len(files) >= MAX_FILES:
                        return files, True
                    path = directory / entry.name
                    try:
                        info = permitted_info(path, blocked)
                    except OSError:
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        pending.append(path)
                    elif path.suffix.lower() in SUFFIXES and len(path.name) <= 160 and eligible(info):
                        files[path.relative_to(root).as_posix()] = file_identity(info)
        except OSError:
            if directory == root:
                raise
    return files, False


def directory_listing(raw, owner, blocked):
    try:
        root = validate_root(raw, blocked)
        files, truncated = scan(root, blocked)
    except PermissionError:
        raise HTTPException(403, 'Directory is unavailable for local intake') from None
    except (OSError, ValueError):
        raise HTTPException(404, 'Local directory not found or unreadable') from None
    now = time.monotonic()
    listing_id = secrets.token_urlsafe(24)
    with _lock:
        for key in [k for k, selection in _listings.items() if selection[0] <= now]:
            del _listings[key]
        owned = [k for k, selection in _listings.items() if selection[1] == owner]
        if len(owned) >= 8:
            del _listings[owned[0]]
        if len(_listings) >= 128:
            _listings.popitem(last=False)
        _listings[listing_id] = (now + LIFETIME, owner, root, files)
    return {'listing_id': listing_id, 'truncated': truncated,
            'files': [{'name': Path(rel).name, 'relative_path': rel, 'size': files[rel][2]}
                      for rel in sorted(files, key=str.casefold)]}


def read_selection(listing_id, relative, owner, blocked):
    with _lock:
        selection = _listings.get(listing_id)
        if not selection or selection[1] != owner or selection[0] <= time.monotonic() or relative not in selection[3]:
            raise HTTPException(404, 'Local directory selection unavailable; read the directory again')
        root, expected = selection[2], selection[3][relative]
    path = root / relative
    try:
        validate_root(str(path.parent), blocked)
        info = permitted_info(path, blocked)
        if not eligible(info) or file_identity(info) != expected:
            raise ValueError
        flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
        with os.fdopen(os.open(path, flags), 'rb') as handle:
            info = os.fstat(handle.fileno())
            if not eligible(info) or file_identity(info) != expected:
                raise ValueError
            content = handle.read(expected[2] + 1)
            if len(content) != expected[2] or file_identity(os.fstat(handle.fileno())) != expected:
                raise ValueError
    except (OSError, ValueError):
        raise HTTPException(409, 'Local source changed or unavailable; read the directory again') from None
    return path.name, content
