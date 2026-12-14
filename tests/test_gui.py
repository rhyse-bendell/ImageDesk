"""Fullscreen sorting regression tests (requires a graphical Tk display)."""
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from imagedesk import gui


class FullscreenSortingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.source = root / 'source'
        self.destination = root / 'sorted'
        self.source.mkdir(); self.destination.mkdir()
        for name in ('a.png', 'b.png', 'c.png'):
            with Image.new('RGB', (3000, 1500), 'navy') as im:
                im.save(self.source / name)
        settings = patch.object(gui, 'SETTINGS', root / 'settings.json')
        settings.start(); self.addCleanup(settings.stop)
        try:
            self.app = gui.ImageDesk()
        except tk.TclError as exc:
            self.skipTest(f'Tk display unavailable: {exc}')
        self.addCleanup(self.app.destroy)
        self.app.source.set(str(self.source))
        self.app.mappings = [{'key': 'left', 'folder': str(self.destination)},
                             {'key': 'f11', 'folder': str(self.destination)}]
        self.app.show_page('sort')
        self.app.update()

    def key(self, keysym):
        canvas = self.app._active_canvas()
        canvas.focus_force(); self.app.update()
        canvas.event_generate('<KeyPress>', keysym=keysym)
        self.app.update()
        # Escape destroys the fullscreen canvas; release on the surviving one.
        self.app._active_canvas().event_generate('<KeyRelease>', keysym=keysym)
        self.app.update()

    def test_fullscreen_sort_skip_undo_and_return(self):
        app = self.app
        app.enter_fullscreen(); app.update()
        session = app.session
        self.assertIsNotNone(session)
        self.assertIsNotNone(app.fullscreen_canvas)
        self.assertEqual(app.current_image.size, (3000, 1500))
        self.assertEqual(app.fullscreen_canvas.cget('bg'), 'black')
        self.assertAlmostEqual(app.photo.width() / app.photo.height(), 2, delta=.02)
        self.key('Tab')
        self.assertIs(app.focus_get(), app.fullscreen_canvas)
        self.key('Left')
        self.assertTrue((self.destination / 'a.png').exists())
        self.assertEqual(session.current.name, 'b.png')
        self.key('space')
        self.assertEqual(session.current.name, 'c.png')
        self.key('BackSpace')
        self.assertEqual(session.current.name, 'b.png')
        self.key('F11')
        self.assertTrue((self.destination / 'b.png').exists())
        self.assertEqual(session.current.name, 'c.png')
        self.key('Escape')
        self.assertIsNone(app.fullscreen_canvas)
        self.assertIs(app.session, session)
        self.assertFalse(app.sort_active)
        self.assertEqual(session.current.name, 'c.png')
        self.key('Left')  # Setup hotkeys are paused.
        self.assertEqual(session.current.name, 'c.png')
        app.enter_fullscreen(); app.update()
        self.key('BackSpace')
        self.assertEqual(session.current.name, 'b.png')
        self.assertTrue((self.source / 'b.png').exists())
        self.key('Left'); self.key('Left')
        self.assertIsNone(session.current)
        self.assertIsNotNone(app.fullscreen_canvas)
        self.key('BackSpace')
        self.assertEqual(session.current.name, 'c.png')
        self.key('Escape')
        self.assertIsNone(app.fullscreen_canvas)


if __name__ == '__main__':
    unittest.main()
