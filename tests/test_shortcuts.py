import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from imagedesk.shortcuts import MappingDialog, canonical_key, validate_mapping, shortcut_modified


class ShortcutValidationTests(unittest.TestCase):
    def test_all_four_arrows_and_common_keys(self):
        for key in ('Left', 'Right', 'Up', 'Down', 'F11', 'a', '9'):
            self.assertEqual(canonical_key(key), key.lower())
        self.assertEqual(canonical_key('Down arrow'), 'down')
        for key in ('space', 'BackSpace', 'Escape', 'Tab', 'Return', 'Ctrl+a', 'F13'):
            with self.subTest(key=key), self.assertRaises(ValueError):
                canonical_key(key)

    def test_platform_modifier_flags(self):
        for state in (0, 0x8, 0x2, 0x20, 0x40000, 0x8 | 0x2 | 0x20):
            self.assertFalse(shortcut_modified(state, 'win32'), hex(state))
        for state in (0x4, 0x20000, 0x8 | 0x4, 0x8 | 0x20000):
            self.assertTrue(shortcut_modified(state, 'win32'), hex(state))
        self.assertTrue(shortcut_modified(0x8, 'x11'))
        self.assertFalse(shortcut_modified(0x10, 'x11'))

    def test_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source'; source.mkdir()
            dest = root / 'dest'; dest.mkdir()
            self.assertEqual(validate_mapping('Up', str(dest), str(source), {'left'}),
                             {'key': 'up', 'folder': str(dest.resolve())})
            for key, folder, other in [('Left', str(dest), {'left'}),
                                       ('Up', str(source), set()),
                                       ('Up', str(root / 'missing'), set())]:
                with self.assertRaises(ValueError):
                    validate_mapping(key, folder, str(source), other)


class ShortcutDialogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.source = root / 'source'; self.source.mkdir()
        self.old = root / 'old'; self.old.mkdir()
        self.new = root / 'new'; self.new.mkdir()
        try:
            self.app = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f'Tk display unavailable: {exc}')
        self.addCleanup(self.app.destroy)
        self.app.update()

    def dialog(self):
        d = MappingDialog(self.app, {'key': 'left', 'folder': str(self.old)}, str(self.source), {'right'})
        self.app.update()
        return d

    def test_change_folder_without_reassigning_key(self):
        d = self.dialog()
        with patch('imagedesk.shortcuts.filedialog.askdirectory', return_value=str(self.new)):
            d._browse()
        d._save()
        self.assertEqual(d.result, {'key': 'left', 'folder': str(self.new.resolve())})

    def test_direct_key_capture_and_duplicate_guard(self):
        d = self.dialog()
        d._arm_capture(); self.app.update()
        self.assertIs(self.app.focus_get(), d.capture)
        for key, expected in [('Up', 'up'), ('Right', 'up'), ('Down', 'down'), ('space', 'down'), ('F12', 'f12')]:
            d.capture.event_generate('<KeyPress>', keysym=key)
            self.app.update()
            self.assertEqual(d.key, expected)
        d._save()
        self.assertEqual(d.result, {'key': 'f12', 'folder': str(self.old.resolve())})

    def test_windows_numlock_capture_and_dropdown(self):
        d = self.dialog()
        d.windowing_system = 'win32'
        d._arm_capture(); self.app.update()
        d.capture.event_generate('<KeyPress>', keysym='Up', state=0x8)
        self.app.update()
        self.assertEqual(d.key, 'up')
        d.capture.event_generate('<KeyPress>', keysym='Down', state=0x8 | 0x20000)
        self.app.update()
        self.assertEqual(d.key, 'up')
        self.assertNotIn('Right →', d.key_picker['values'])
        d.key_picker.set('↓ Down')
        d.key_picker.event_generate('<<ComboboxSelected>>')
        self.app.update()
        self.assertEqual(d.key, 'down')
        d._save()
        self.assertEqual(d.result['key'], 'down')

    def test_cancel_does_not_return_mapping(self):
        d = self.dialog(); d.folder.set(str(self.new)); d.destroy()
        self.assertIsNone(d.result)

class MappingWorkspaceTests(unittest.TestCase):
    def test_change_folder_in_place_and_persist(self):
        from imagedesk import gui
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source'; source.mkdir()
            old = root / 'old'; old.mkdir()
            new = root / 'new'; new.mkdir()
            with patch.object(gui, 'SETTINGS', root / 'settings.json'):
                try:
                    app = gui.ImageDesk()
                except tk.TclError as exc:
                    self.skipTest(f'Tk display unavailable: {exc}')
                try:
                    app.source.set(str(source))
                    app.mappings = [{'key': 'left', 'folder': str(old)}, {'key': 'right', 'folder': ''}]
                    app.show_page('sort'); app._mapping_refresh(select=0); app.update()
                    with patch('imagedesk.gui.filedialog.askdirectory', return_value=str(new)):
                        app.change_mapping_folder()
                    self.assertEqual(app.mappings[0], {'key': 'left', 'folder': str(new.resolve())})
                    self.assertEqual(len(app.mappings), 2)
                    self.assertEqual(app._selected_index(), 0)
                    self.assertEqual(json.loads((root / 'settings.json').read_text())['mappings'], app.mappings)
                finally:
                    for job in app.tk.splitlist(app.tk.call('after', 'info')):
                        app.after_cancel(job)
                    app.destroy()


if __name__ == '__main__': unittest.main()
