import tempfile
import unittest
from pathlib import Path
from PIL import Image
from imagedesk.core import (HEIF_AVAILABLE, SortSession, batch_convert, verify_batch,
                            scan_images, open_image, manifest_path)

class ImageDeskTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.source = self.root/'source'; self.source.mkdir()
        self.output = self.root/'output'; self.output.mkdir()
        self.dest = self.root/'dest'; self.dest.mkdir()
    def tearDown(self): self.tmp.cleanup()
    def image(self, name='image.png', mode='RGBA', color=(255,0,0,128)):
        p=self.source/name
        with Image.new(mode,(20,10),color) as im: im.save(p)
        return p
    def test_scan_top_level_case_insensitive(self):
        self.image('A.PNG'); self.image('b.png'); (self.source/'notes.txt').write_text('x'); (self.source/'nested').mkdir()
        with Image.new('RGB',(2,2)) as im: im.save(self.source/'nested'/'nested.png')
        self.assertEqual([p.name for p in scan_images(self.source)],['A.PNG','b.png'])
    def test_jpeg_conversion_and_verify(self):
        self.image(); r=batch_convert(self.source,self.output,'JPEG',100)
        self.assertEqual(r['converted'],1); self.assertEqual(verify_batch(self.source,self.output,'JPEG')['verified'],1)
        with Image.open(self.output/'image.jpg') as im: self.assertEqual(im.mode,'RGB'); self.assertEqual(im.size,(20,10))
        self.assertTrue((self.source/'image.png').exists())
    def test_png_preserves_transparency(self):
        self.image(); batch_convert(self.source,self.output,'PNG',compression=9)
        with Image.open(self.output/'image.png') as im: self.assertEqual(im.getpixel((0,0)),(255,0,0,128))
    def test_webp_lossless(self):
        self.image(); r=batch_convert(self.source,self.output,'WEBP',webp_lossless=True)
        self.assertEqual(r['converted'],1)
        with Image.open(self.output/'image.webp') as im: self.assertEqual(im.getpixel((0,0)),(255,0,0,128))
    def test_collision_and_manifest(self):
        self.image('same.png'); self.image('same.bmp','RGB',(0,0,0)); existing=self.output/'same.jpg'; existing.write_bytes(b'original')
        self.assertEqual(batch_convert(self.source,self.output,'JPEG')['converted'],2)
        self.assertEqual(existing.read_bytes(),b'original'); self.assertEqual(verify_batch(self.source,self.output,'JPEG')['verified'],2)
    def test_missing_corrupt_recovery(self):
        p=self.image(); batch_convert(self.source,self.output,'JPEG'); (self.output/'image.jpg').unlink()
        result=verify_batch(self.source,self.output,'JPEG',recover=True)
        self.assertEqual((result['failed'],result['recovered']),(1,1)); self.assertEqual((self.output/'Unsuccessful'/p.name).read_bytes(),p.read_bytes())
    def test_corrupt_source(self):
        (self.source/'bad.heic').write_bytes(b'bad'); r=batch_convert(self.source,self.output,'PNG')
        self.assertEqual(r['failed'],1); self.assertEqual(verify_batch(self.source,self.output,'PNG',recover=True)['recovered'],1)
    def test_untracked_not_verified(self):
        self.image(); (self.output/'image.png').write_bytes((self.source/'image.png').read_bytes())
        r=verify_batch(self.source,self.output,'PNG'); self.assertEqual((r['verified'],r['untracked']),(0,1))
    def test_sort_move_undo_collision(self):
        p=self.image(); existing=self.dest/p.name; existing.write_bytes(b'keep')
        session=SortSession(self.source); target=session.sort(self.dest); self.assertFalse(p.exists()); self.assertEqual(existing.read_bytes(),b'keep')
        session.undo(); self.assertTrue(p.exists()); self.assertFalse(target.exists()); self.assertEqual(session.current,p)
    def test_sort_copy_skip_undo(self):
        a=self.image('a.png'); b=self.image('b.png'); s=SortSession(self.source); s.skip(); self.assertEqual(s.current,b)
        t=s.sort(self.dest,'copy'); self.assertTrue(b.exists()); s.undo(); self.assertFalse(t.exists()); s.undo(); self.assertEqual(s.current,a)
    def test_undo_refuses_overwrite(self):
        p=self.image(); s=SortSession(self.source); t=s.sort(self.dest); p.write_bytes(b'new')
        with self.assertRaises(FileExistsError): s.undo()
        self.assertEqual(p.read_bytes(),b'new'); self.assertTrue(t.exists())
    def test_modified_destination_refuses_undo(self):
        p=self.image(); s=SortSession(self.source); t=s.sort(self.dest); t.write_bytes(b'changed')
        with self.assertRaises(ValueError): s.undo()
        self.assertTrue(t.exists()); self.assertFalse(p.exists())
    def test_cancel(self):
        self.image(); r=batch_convert(self.source,self.output,'PNG',cancelled=lambda:True); self.assertTrue(r['cancelled']); self.assertEqual(r['converted'],0)
    def test_same_folder_refused(self):
        self.image();
        with self.assertRaises(ValueError): batch_convert(self.source,self.source,'JPEG')
    def test_exif_rotation(self):
        p=self.source/'rotated.jpg'
        with Image.new('RGB',(20,10)) as im:
            exif=im.getexif();exif[274]=6; im.save(p,exif=exif)
        batch_convert(self.source,self.output,'PNG')
        with Image.open(self.output/'rotated.png') as im: self.assertEqual(im.size,(10,20)); self.assertNotEqual(im.getexif().get(274),6)
    @unittest.skipUnless(HEIF_AVAILABLE,'pillow-heif unavailable')
    def test_heic_round_trip(self):
        p=self.source/'sample_live.HEIC'
        with Image.new('RGB',(24,16),(34,100,180)) as im: im.save(p,format='HEIF')
        with open_image(p) as im: self.assertEqual(im.size,(24,16))
        self.assertEqual(batch_convert(self.source,self.output,'JPEG',heif_only=True)['converted'],1)
        self.assertEqual(verify_batch(self.source,self.output,'JPEG',heif_only=True)['verified'],1)
if __name__=='__main__': unittest.main()
