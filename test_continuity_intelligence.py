"""Offline next-clip reference tests; no paid or live provider calls."""
import os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
os.environ.setdefault('DEXY_DATA_DIR',tempfile.mkdtemp(prefix='dexy-continuity-'))
import studio_web as s
import engine as e

class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=Path(self.temp.name)
        prev=s.ROOT
        s.ROOT=root
        self.addCleanup(setattr,s,'ROOT',prev)
        self.p=s.project('test',True)
        self.video=self.p/'Media'/'previous.mp4'
        # Three actual seconds at 320x180, final scene not black; no network.
        e.ff(['-f','lavfi','-i','testsrc2=size=320x180:rate=10:duration=3','-c:v','libx264','-pix_fmt','yuv420p',self.video])
        self.face=self.p/'Media'/'Actor face.png'
        Image.new('RGB',(320,180),'red').save(self.face)

    def test_lossless_size_and_cached_source(self):
        before=self.video.read_bytes()
        first=s.boundary_reference(self.p,self.video.name,'seedance-2.5',10,'720p','16:9',[self.face],[])
        self.assertIsNotNone(first)
        self.assertEqual(first['source_file'],self.video.name)
        self.assertEqual(first['position'],'last')
        with Image.open(s.target(self.p,first['file'])) as im:self.assertEqual(im.size,(320,180))
        with patch.object(e,'last_usable_frame',side_effect=AssertionError('must reuse cached still')):
            second=s.boundary_reference(self.p,self.video.name,'seedance-2.5',10,'720p','16:9',[self.face],[])
        self.assertEqual(first['file'],second['file'])
        self.assertEqual(before,self.video.read_bytes())

    def test_full_capacity_does_not_displace_master(self):
        with patch.object(e,'last_usable_frame',side_effect=AssertionError('capacity check must come first')):
            self.assertIsNone(s.boundary_reference(self.p,self.video.name,'seedance-2.5',10,'720p','16:9',[self.face]*30,[]))
        self.assertFalse(list((self.p/'Media').glob('reference_boundary*')))

    def test_black_tail_uses_clean_earlier_frame(self):
        out=self.p/'Media'/'blacktail.mp4'
        e.ff(['-i',self.video,'-vf','drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:enable=gte(t\\,2.7)','-c:v','libx264','-pix_fmt','yuv420p',out])
        frame=s.boundary_reference(self.p,out.name,'seedance-2.5',10,'720p','16:9',[self.face],[])
        self.assertIsNotNone(frame)
        self.assertIsInstance(frame['position'],float)
        with Image.open(s.target(self.p,frame['file'])) as im:self.assertGreater(im.convert('L').getextrema()[1],16)

    def test_selected_reference_scope_and_silent_character(self):
        body=self.p/'Media'/'Actor body.png';body.write_bytes(b'image')
        other=self.p/'Media'/'Other face.png';other.write_bytes(b'image')
        s.remember(self.p,'Actor',[self.face.name,body.name])
        s.remember(self.p,'Other',[other.name])
        allowed=[self.face.name,body.name,other.name]
        self.assertEqual(s.scene_reference_files(self.p,allowed,{'reference_files':[self.face.name],'speakers':[],'prompt':'Actor silently sits.'}),[self.face.name,body.name])
        self.assertEqual(s.scene_reference_files(self.p,allowed,{'reference_files':[other.name,'invented.png'],'speakers':[],'prompt':'Other enters.'}),[other.name])

if __name__=='__main__':unittest.main()
