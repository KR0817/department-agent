"""Bind Kimi through a local Windows password field."""
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import ttk

from kimi_binding import BindingError, bind_current, bind_key


def run_dialog(reuse_current=False, provider='kimi'):
    names = {'kimi': 'Kimi', 'deepseek': 'DeepSeek'}
    if provider not in names:
        raise BindingError('invalid_provider')
    name = names[provider]
    try:
        root = tk.Tk()
    except tk.TclError:
        raise BindingError('native_window_unavailable') from None
    root.title(f'\u79d1\u5ba4\u52a9\u624b \u00b7 \u7ed1\u5b9a {name}')
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=(24, 20))
    frame.grid(sticky='nsew')
    ttk.Label(frame, text=f'\u7ed1\u5b9a {name}', font=('Microsoft YaHei UI', 14, 'bold')).grid(
        row=0, column=0, columnspan=2, sticky='w')
    ttk.Label(frame, text='\u4fdd\u5b58\u5230\u8fd9\u53f0\u7535\u8111\u7684\u5f53\u524d Windows \u8d26\u6237\uff0c\u5de5\u4f5c\u53f0\u91cd\u542f\u540e\u81ea\u52a8\u4f7f\u7528\u3002').grid(
        row=1, column=0, columnspan=2, sticky='w', pady=(6, 16))
    label = 'Kimi \u4e2d\u56fd\u7ad9' if provider == 'kimi' else 'DeepSeek \u5f00\u653e\u5e73\u53f0'
    ttk.Label(frame, text=f'{label} API \u5bc6\u94a5').grid(row=2, column=0, sticky='w')
    entry = ttk.Entry(frame, width=45, show='\u25cf', exportselection=False)
    entry.grid(row=3, column=0, sticky='ew', padx=(0, 10), pady=5)
    messages = Queue()
    status = tk.StringVar(value='\u53ef\u6309 Ctrl+V \u6216\u70b9\u51fb\u201c\u7c98\u8d34\u201d\u3002')
    pending = False
    saved = False

    def paste(event=None):
        if not pending and not saved:
            entry.focus_set()
            entry.event_generate('<<Paste>>')
        return 'break'

    for shortcut in ('<Control-v>', '<Control-V>', '<Shift-Insert>'):
        entry.bind(shortcut, paste)
    paste_button = ttk.Button(frame, text='\u7c98\u8d34', command=paste)
    paste_button.grid(row=3, column=1, sticky='ew')
    ttk.Label(frame, textvariable=status, wraplength=410).grid(
        row=4, column=0, columnspan=2, sticky='w', pady=(6, 14))
    actions = ttk.Frame(frame)
    actions.grid(row=5, column=0, columnspan=2, sticky='e')

    def close():
        if not pending:
            root.destroy()

    def submit(current=False):
        nonlocal pending
        if pending or saved:
            return
        candidate = '' if current else entry.get().strip()
        if not current and not candidate:
            status.set('\u8bf7\u5148\u7c98\u8d34\u5bc6\u94a5\u3002')
            entry.focus_set()
            return
        pending = True
        for item in controls:
            item.state(['disabled'])
        status.set(f'\u6b63\u5728\u9a8c\u8bc1 {name} \u8bbf\u95ee\u6743\u9650\u2026')

        def verify():
            try:
                if current:
                    bind_current(provider=provider)
                else:
                    bind_key(candidate, provider=provider)
                messages.put('bound')
            except BindingError as exc:
                messages.put(exc.code)
            except Exception:
                messages.put('binding_unavailable')

        Thread(target=verify, daemon=True).start()
        root.after(100, finish)

    def finish():
        nonlocal pending, saved
        try:
            outcome = messages.get_nowait()
        except Empty:
            root.after(100, finish)
            return
        pending = False
        if outcome == 'bound':
            saved = True
            entry.state(['!disabled'])
            entry.delete(0, 'end')
            entry.state(['disabled'])
            status.set('\u7ed1\u5b9a\u6210\u529f\uff0c\u91cd\u542f\u5de5\u4f5c\u53f0\u540e\u4f1a\u81ea\u52a8\u4f7f\u7528\u3002')
            root.after(1200, close)
            return
        explanations = {
            'invalid_key_format': '\u5bc6\u94a5\u683c\u5f0f\u6709\u8bef\uff0c\u8bf7\u91cd\u65b0\u590d\u5236\u5b8c\u6574\u7684 API \u5bc6\u94a5\u3002',
            'api_authentication_failed': f'{name} \u62d2\u7edd\u4e86\u8be5\u5bc6\u94a5\uff08401\uff09\uff0c\u8bf7\u4f7f\u7528{label}\u7684 API \u5bc6\u94a5\u3002',
            'api_permission_denied': f'{name} \u62d2\u7edd\u8bbf\u95ee\uff08403\uff09\uff0c\u8bf7\u6838\u5bf9\u8d26\u53f7\u6743\u9650\u3002',
            'api_model_unavailable': '\u5f53\u524d\u8d26\u53f7\u5c1a\u672a\u5f00\u901a\u5de5\u4f5c\u53f0\u6240\u9009\u6a21\u578b\u3002',
            'api_key_missing': f'\u5f53\u524d\u914d\u7f6e\u4e2d\u6ca1\u6709\u5bc6\u94a5\uff0c\u8bf7\u7c98\u8d34{label}\u7684 API \u5bc6\u94a5\u3002',
            'api_rate_limited': f'{name} \u8bf7\u6c42\u9891\u7387\u53d7\u9650\uff0c\u8bf7\u7a0d\u540e\u91cd\u8bd5\u3002',
            'binding_unavailable': '\u65e0\u6cd5\u4fdd\u5b58\u5230 Windows \u51ed\u636e\u7ba1\u7406\u5668\uff0c\u8bf7\u68c0\u67e5\u5f53\u524d\u8d26\u6237\u540e\u91cd\u8bd5\u3002',
        }
        status.set(explanations.get(outcome, '\u672c\u6b21\u9a8c\u8bc1\u672a\u5b8c\u6210\uff0c\u8bf7\u68c0\u67e5\u7f51\u7edc\u540e\u91cd\u8bd5\u3002'))
        for item in controls:
            item.state(['!disabled'])
        entry.focus_set()
        entry.selection_range(0, 'end')

    cancel = ttk.Button(actions, text='\u53d6\u6d88', command=close)
    cancel.pack(side='left', padx=(0, 8))
    save = ttk.Button(actions, text='\u9a8c\u8bc1\u5e76\u7ed1\u5b9a', command=submit)
    save.pack(side='right')
    controls = [entry, paste_button, cancel, save]
    if reuse_current:
        reuse = ttk.Button(actions, text='\u4f7f\u7528\u5f53\u524d\u914d\u7f6e', command=lambda: submit(True))
        reuse.pack(side='right', padx=(0, 8))
        controls.append(reuse)
    entry.bind('<Return>', lambda event: submit())
    root.bind('<Escape>', lambda event: close())
    root.protocol('WM_DELETE_WINDOW', close)
    root.update_idletasks()
    x = max(0, (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2)
    y = max(0, (root.winfo_screenheight() - root.winfo_reqheight()) // 3)
    root.geometry(f'+{x}+{y}')
    root.attributes('-topmost', True)
    root.after(400, lambda: root.attributes('-topmost', False))
    root.after(50, entry.focus_force)
    root.mainloop()
    if not saved:
        raise BindingError('binding_cancelled')
    return {'status': 'bound'}
