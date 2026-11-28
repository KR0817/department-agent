"""Exercise paste, retry and provider selection without using the OS clipboard."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'clinical'))


@unittest.skipUnless(sys.platform == 'win32', 'Windows desktop binding')
class BindingDialogTest(unittest.TestCase):
    def test_paste_and_retry_stay_with_selected_provider(self):
        import tkinter as tk
        from tkinter import ttk
        import kimi_binding_dialog as dialog

        root = tk.Tk()
        root.withdraw()
        errors = []
        calls = []

        def verify(candidate, provider):
            calls.append((provider, candidate))
            if len(calls) == 1:
                raise dialog.BindingError('api_authentication_failed')

        def widgets(parent):
            for child in parent.winfo_children():
                yield child
                yield from widgets(child)

        def drive():
            try:
                items = list(widgets(root))
                entry = next(w for w in items if isinstance(w, ttk.Entry))
                buttons = {w.cget('text'): w for w in items if isinstance(w, ttk.Button)}
                self.assertTrue(entry.cget('show'))
                self.assertTrue(entry.bind('<Control-v>'))
                self.assertTrue(entry.bind('<Shift-Insert>'))
                paste = buttons['\u7c98\u8d34']
                save = buttons['\u9a8c\u8bc1\u5e76\u7ed1\u5b9a']
                def fake_paste(event):
                    entry.delete(0, 'end')
                    entry.insert(0, 'synthetic-example')
                    return 'break'
                entry.bind('<<Paste>>', fake_paste)
                paste.invoke()
                self.assertEqual(entry.get(), 'synthetic-example')
                save.invoke()
                def retry():
                    if save.instate(['disabled']):
                        root.after(20, retry)
                        return
                    save.invoke()
                root.after(20, retry)
            except Exception as exc:
                errors.append(exc)
                root.destroy()

        root.after(10, drive)
        root.after(5000, root.destroy)
        with patch.object(dialog.tk, 'Tk', return_value=root), patch.object(dialog, 'bind_key', side_effect=verify):
            try:
                result = dialog.run_dialog(provider='deepseek')
            finally:
                if errors:
                    raise errors[0]
        self.assertEqual(result, {'status': 'bound'})
        self.assertEqual(calls, [('deepseek', 'synthetic-example')] * 2)
