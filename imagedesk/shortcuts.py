"""Shortcut validation and a modal, direct-key-capture destination editor."""
from __future__ import annotations
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog

RESERVED = {'space', 'backspace', 'escape', 'tab', 'return', 'kp_enter'}
ARROWS = {'left', 'right', 'up', 'down'}
ASSIGNABLE_KEYS = ('left', 'right', 'up', 'down', *'abcdefghijklmnopqrstuvwxyz0123456789',
                   *(f'f{i}' for i in range(1, 13)))


def shortcut_modified(state: int, windowing_system: str) -> bool:
    # Tk on Win32 reports Num Lock as Mod1 (0x8), not Alt.
    # Win32 Alt is 0x20000; X11 Alt is normally Mod1.
    mask = 0x4 | 0x20000
    if windowing_system != 'win32':
        mask |= 0x8
    return bool(state & mask)


def canonical_key(value: str) -> str:
    key = value.strip().lower()
    aliases = {f'{direction} arrow': direction for direction in ARROWS}
    aliases.update({f'arrow{direction}': direction for direction in ARROWS})
    key = aliases.get(key, key)
    if key in RESERVED or not (key in ARROWS or
            (len(key) == 1 and key.isascii() and key.isalnum()) or
            key in {f'f{i}' for i in range(1, 13)}):
        raise ValueError('Choose an arrow key, letter, number or F1–F12. Space, Backspace, Escape, Tab and Enter are reserved.')
    return key


def pretty_key(key: str) -> str:
    return {'left': '← Left', 'right': 'Right →', 'up': '↑ Up', 'down': '↓ Down'}.get(key, key.upper())


def validate_mapping(key, folder, source, other_keys):
    key = canonical_key(key)
    if key in other_keys:
        raise ValueError('This shortcut is already assigned to another destination.')
    if not folder.strip():
        raise ValueError('Choose a destination folder.')
    path = Path(folder.strip()).expanduser().resolve()
    if not path.is_dir():
        raise ValueError('Choose an existing destination folder.')
    if source.strip() and path == Path(source).expanduser().resolve():
        raise ValueError('Choose a folder different from the source.')
    return {'key': key, 'folder': str(path)}


class MappingDialog(tk.Toplevel):
    def __init__(self, parent, old, source, other_keys):
        super().__init__(parent)
        self.withdraw()
        self.title('Edit destination' if old['key'] else 'Add destination')
        self.transient(parent)
        self.resizable(True, False)
        self.minsize(530, 0)
        self.result = None
        self.source = source
        self.other_keys = set(other_keys)
        self.key = old['key']
        self.windowing_system = self.tk.call('tk', 'windowingsystem')
        self.available = {pretty_key(k): k for k in ASSIGNABLE_KEYS if k not in self.other_keys or k == self.key}
        self.key_display = tk.StringVar(self, pretty_key(self.key) if self.key else '')
        self.capture_status = tk.StringVar(self, 'Click Capture key, or select a key from the list.')
        self.folder = tk.StringVar(self, old['folder'])
        self.error = tk.StringVar(self, '')
        body = ttk.Frame(self, padding=18)
        body.pack(fill='both', expand=True)
        body.columnconfigure(0, weight=1)
        ttk.Label(body, text='Keyboard shortcut', font=('Segoe UI', 11, 'bold')).grid(row=0, column=0, sticky='w')
        ttk.Label(body, text='Select a key from the list, or capture a physical keypress.').grid(row=1, column=0, columnspan=2, sticky='w', pady=(3, 5))
        self.key_picker = ttk.Combobox(body, textvariable=self.key_display, values=list(self.available),
                                       state='readonly', width=20)
        self.key_picker.grid(row=2, column=0, sticky='ew')
        self.key_picker.bind('<<ComboboxSelected>>', self._select_key)
        ttk.Button(body, text='Capture key', command=self._arm_capture).grid(row=2, column=1, padx=(8, 0))
        self.capture = tk.Label(body, textvariable=self.capture_status, takefocus=True,
                                bg='#e6ebef', fg='#182638', anchor='w', padx=8, pady=8,
                                highlightthickness=2, highlightbackground='#e6ebef', highlightcolor='#176b75')
        self.capture.grid(row=3, column=0, columnspan=2, sticky='ew', pady=(5, 14))
        self.capture.bind('<KeyPress>', self._capture_key)
        self.capture.bind('<Button-1>', lambda e: self._arm_capture())
        self.capture.bind('<FocusIn>', lambda e: self.capture_status.set('Listening — press the desired key now.'))
        self.capture.bind('<FocusOut>', lambda e: self.capture_status.set('Click Capture key, or select a key from the list.'))
        ttk.Label(body, text='Destination folder', font=('Segoe UI', 11, 'bold')).grid(row=4, column=0, sticky='w')
        ttk.Label(body, text='Change the folder without changing its shortcut.').grid(row=5, column=0, columnspan=2, sticky='w', pady=(3, 5))
        self.folder_entry = ttk.Entry(body, textvariable=self.folder)
        self.folder_entry.grid(row=6, column=0, sticky='ew')
        self.browse_button = ttk.Button(body, text='Browse…', command=self._browse)
        self.browse_button.grid(row=6, column=1, padx=(8, 0))
        ttk.Label(body, textvariable=self.error, foreground='#b42318', wraplength=480).grid(row=7, column=0, columnspan=2, sticky='w', pady=(8, 0))
        buttons = ttk.Frame(body)
        buttons.grid(row=8, column=0, columnspan=2, sticky='e', pady=(12, 0))
        ttk.Button(buttons, text='Cancel', command=self.destroy).pack(side='left', padx=(0, 8))
        ttk.Button(buttons, text='Save', command=self._save, style='Accent.TButton').pack(side='left')
        self.bind('<Escape>', lambda e: self.destroy())
        self.bind('<Return>', lambda e: self._save())
        self.protocol('WM_DELETE_WINDOW', self.destroy)
        self.update_idletasks()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - self.winfo_reqwidth()) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - self.winfo_reqheight()) // 2)
        self.geometry(f'+{x}+{y}')
        self.deiconify()
        self.wait_visibility()
        self.grab_set()
        (self.browse_button if self.key else self.key_picker).focus_set()

    def _arm_capture(self):
        # A plain focusable surface avoids entry/combobox arrow-navigation bindings.
        self.capture.focus_force()
        self.capture_status.set('Listening — press the desired key now.')
        self.error.set('')

    def _select_key(self, event=None):
        key = self.available.get(self.key_display.get())
        if key is not None:
            self.key = key
            self.error.set('')
            self.capture_status.set(f'Selected {pretty_key(key)}. Click Capture key to change it.')

    def _capture_key(self, event):
        if event.keysym.lower() in ('tab', 'iso_left_tab', 'escape', 'return'):
            return None  # Leave normal dialog navigation/Save/Cancel intact.
        if shortcut_modified(event.state, self.windowing_system):
            self.error.set('Use a single key without Ctrl or Alt.')
            return 'break'
        try:
            key = canonical_key(event.keysym)
            if key in self.other_keys:
                raise ValueError('This shortcut is already assigned to another destination.')
        except ValueError as exc:
            self.error.set(str(exc))
            return 'break'
        self.key = key
        self.key_display.set(pretty_key(key))
        self.capture_status.set(f'Captured {pretty_key(key)} — press another key or click Save.')
        self.error.set('')
        return 'break'

    def _browse(self):
        current = self.folder.get().strip()
        initial = current if current and Path(current).is_dir() else self.source
        selected = filedialog.askdirectory(parent=self, title='Choose destination folder',
                                           initialdir=initial if initial and Path(initial).is_dir() else None,
                                           mustexist=True)
        if selected:
            self.folder.set(selected)
            self.error.set('')
        self.browse_button.focus_set()

    def _save(self):
        try:
            self.result = validate_mapping(self.key, self.folder.get(), self.source, self.other_keys)
        except (ValueError, OSError, RuntimeError) as exc:
            self.error.set(str(exc))
            return
        self.destroy()
