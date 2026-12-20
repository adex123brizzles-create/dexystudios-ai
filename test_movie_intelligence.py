"""Offline film review tests: real FFmpeg proxies, mocked provider, no charges."""
import os, tempfile, time, unittest, hashlib
from pathlib import Path
from unittest.mock import patch
os.environ['DEXY_DATA_DIR']=tempfile.mkdtemp(prefix='dexy-movie-tests-')
import studio_web as s
import movie_intelligence as m

class MovieTests(unittest.TestCase):
    def setUp(self):
        self.p=s.project(self.id().split('.')[-1],create=True)
        self.source=self.p/'Media'/'film.mp4'
        duration=600 if self._testMethodName=='test_complete_real_proxies_and_memory' else 185
        s.e.ff(['-f','lavfi','-i',f'color=c=orange:s=160x90:r=12:d={duration}','-f','lavfi','-i',f'sine=frequency=440:sample_rate=16000:duration={duration}','-c:v','libx264','-preset','ultrafast','-threads','1','-c:a','aac','-shortest',self.source],60)
        self.digest=hashlib.sha256(self.source.read_bytes()).digest()
        self.api=s.MOVIE_INTELLIGENCE
        self.key=patch.dict(s.KEYS,{'gemini':'offline-test-key'});self.key.start();self.addCleanup(self.key.stop)
    def payload(self):
        plan=self.api.preview(self.p,self.source.name)
        return dict(request_id='a'*32,source=plan['source'],analysis_requests=plan['analysis_requests'],model=plan['model'],focus='Lion scar',confirm=True)
    def wait(self):
        for i in range(1800):
            with s.LOCK:
                job=self.api.status(self.p,'a'*32)
                if job['state']!='running':return job
            time.sleep(.05)
        self.fail('Movie analysis timed out')
    def start(self,b):
        with s.LOCK:return self.api.start(self.p,b)
    def test_complete_real_proxies_and_memory(self):
        calls=[]
        def fake(paths,prompt,context,preprepared=False):
            self.assertTrue(preprepared);i=s.e.info(paths[0]);self.assertTrue(i['audio'])
            ch=context['movie_analysis'];self.assertAlmostEqual(i['duration'],ch['source_end_seconds']-ch['source_start_seconds'],delta=1)
            calls.append(ch);return {'message':'Observed lion, no identity proof.\n\n**Media review:** offline verified stub'}
        with patch.object(s,'native_media_review',side_effect=fake):
            body=self.payload();self.assertEqual(body['analysis_requests'],7)
            self.start(body);self.start(body);job=self.wait()
        self.assertEqual(job['state'],'done',job['message']);self.assertEqual(len(calls),7)
        self.assertEqual([(x['source_start_seconds'],x['source_end_seconds']) for x in calls],[(0,90),(90,180),(180,270),(270,360),(360,450),(450,540),(540,600)])
        self.assertEqual(len(calls[2]['prior_chapters']),2)
        self.assertEqual(len(self.api.context(self.p)['chapters']),7)
        self.assertEqual(self.digest,hashlib.sha256(self.source.read_bytes()).digest())
        self.assertIn('Film intelligence ready',s.e.read_chat(self.p)[-1]['text'])
        with patch.object(s,'director_request',return_value='{"message":"Continue with the lion."}') as request:
            s.director_plan(self.p,'What should happen next in this movie?',[],[])
            self.assertIn('film_intelligence',str(request.call_args))
        self.source.unlink();self.assertIsNone(self.api.context(self.p))
    def test_explicit_approval_and_stop(self):
        calls=[]
        body=self.payload()
        with self.assertRaises(ValueError):self.start(dict(body,confirm=False))
        with self.assertRaises(ValueError):self.start(dict(body,analysis_requests=1))
        def fake(*a,**kw):
            calls.append(1)
            with s.LOCK:self.api.cancel(self.p,'a'*32)
            return {'message':'Observed\n\n**Media review:** offline'}
        with patch.object(s,'native_media_review',side_effect=fake):
            self.start(body);job=self.wait()
        self.assertEqual(job['state'],'cancelled');self.assertEqual(len(calls),1)
        self.assertEqual(len(job['completed']),1);self.assertIsNone(self.api.context(self.p))
    def test_ambiguous_request_never_retried(self):
        with patch.object(s,'native_media_review',side_effect=TimeoutError('ambiguous')) as fake:
            body=self.payload();self.start(body);job=self.wait();self.start(body)
            self.assertEqual(fake.call_count,1)
        self.assertEqual(job['state'],'uncertain');self.assertEqual(job['in_flight'],1)
        self.assertEqual(job['completed'],[]);self.assertIsNone(self.api.context(self.p))
    def test_limits(self):
        self.assertEqual(len(m.intervals(600)),7)
        self.assertEqual(len(m.intervals(1800)),20)
        self.assertEqual(m.intervals(90.5)[-1]['end'],90.5)
        with self.assertRaises(ValueError):m.intervals(1801)

if __name__=='__main__':unittest.main()
