import tempfile,unittest,subprocess
from pathlib import Path
import video_retouch as v
class RetouchTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name);(self.p/'Media').mkdir();self.source=self.p/'Media'/'source.mp4'
  v.run(['-f','lavfi','-i','testsrc2=size=320x180:rate=30:duration=5','-f','lavfi','-i','sine=frequency=600:duration=5','-c:v','libx264','-c:a','aac',self.source])
 def tearDown(self):self.tmp.cleanup()
 def test_plan_and_splice(self):
  j=v.create(self.p,self.source,{'start':1,'end':3.5,'prompt':'Remove scar.'})
  self.assertEqual(j['estimate_usd'],.7);self.assertEqual(j['state'],'review');self.assertEqual(j['end_frame']-j['start_frame'],75)
  path=v.root(self.p)/j['id']/'edited.mp4'
  v.run(['-f','lavfi','-i','color=blue:size=320x180:rate=30:duration=2.5','-c:v','libx264',path])
  v.splice(self.p,j); out=self.p/'Media'/j['output']
  self.assertEqual(v.probe(out)['frames'],150)
  def audio(f):return subprocess.check_output(['ffmpeg','-v','error','-i',str(f),'-map','0:a:0','-c','copy','-f','hash','-hash','sha256','-'])
  self.assertEqual(audio(out),audio(self.source));self.assertTrue(self.source.exists())
 def test_reject_invalid_interval(self):
  for a,b in [(0,1.5),(1,8),(3,2),(float('nan'),3)]:
   with self.assertRaises(ValueError):v.plan(self.source,a,b,'fix')
 def test_requires_key_and_unknown_submission(self):
  j=v.create(self.p,self.source,{'start':1,'end':3,'prompt':'edit'})
  with self.assertRaises(ValueError):v.start(self.p,j['id'],'')
  j['state']='submitting';v.write(self.p,j)
  self.assertEqual(v.status(self.p,j['id'])['state'],'uncertain')
  self.assertEqual(v.start(self.p,j['id'],'fake')['state'],'uncertain')
if __name__=='__main__':unittest.main()
