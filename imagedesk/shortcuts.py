"""Shortcut validation and a modal, direct-key-capture destination editor."""
from __future__ import annotations
import tkinter as tk
from pathlib import Path
from tkinter import ttk, filedialog

RESERVED = {'space', 'backspace', 'escape', 'tab', 'return', 'kp_enter'}
ARROWS = {'left', 'right', 'up', 'down'}
MODIFIER_MASK = 0x4 | 0x8 | 0x20000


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
        self.key_display = tk.StringVar(self, pretty_key(self.key) if self.key else 'Click here and press a key')
        self.folder = tk.StringVar(self, old['folder'])
        self.error = tk.StringVar(self, '')
        body = ttk.Frame(self, padding=18)
        body.pack(fill='both', expand=True)
        body.columnconfigure(0, weight=1)
        ttk.Label(body, text='Keyboard shortcut', font=('Segoe UI', 11, 'bold')).grid(row=0, column=0, sticky='w')
        ttk.Label(body, text='Click the key field, then press the desired key.').grid(row=1, column=0, columnspan=2, sticky='w', pady=(3, 5))
        self.capture = ttk.Entry(body, textvariable=self.key_display, state='readonly', takefocus=True)
        self.capture.grid(row=2, column=0, sticky='ew')
        self.capture.bind('<KeyPress>', self._capture_key)
        self.capture.bind('<Button-1>', lambda e: self.capture.focus_set())
        ttk.Button(body, text='Capture key', command=self.capture.focus_set).grid(row=2, column=1, padx=(8, 0))
        ttk.Label(body, text='All four arrows, A–Z, 0–9, F1–F12.').grid(row=3, column=0, columnspan=2, sticky='w', pady=(4, 14))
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
        (self.browse_button if self.key else self.capture).focus_set()

    def _capture_key(self, event):
        if event.keysym.lower() in ('tab', 'iso_left_tab', 'escape', 'return'):
            return None  # Leave normal dialog navigation/Save/Cancel intact.
        if event.state & MODIFIER_MASK:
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
