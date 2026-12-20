"""Offline regression tests: no provider calls, charges or real project files."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack
os.environ['DEXY_DATA_DIR']=tempfile.mkdtemp(prefix='dexy-production-tests-')
import studio_web as s

SCRIPT='''PRODUCTION INSTRUCTIONS: Use original facial reference catalogue. Preserve music.
CLIP 7 — Recognition
The actor walks along the road and enters the garden. Continue the exact previous shot.
CLIP 8 — Arrival
The actor turns toward the garden entrance. Preserve the character and the score.
CLIP 9 — Departure
The actor walks back to the house and watches quietly, with the same original face.
FINAL ASSEMBLY:
Join all clips.'''
class ProductionTests(unittest.TestCase):
    def setUp(self):
        self.p=s.project(self.id().split('.')[-1][:65],create=True)
        for name in ['source.mp4','actor.png']:(self.p/'Media'/name).write_bytes(b'test')
        self.key=patch.dict(s.KEYS,{'argo':'offline-test-key'});self.key.start();self.addCleanup(self.key.stop)
        self.info=patch.object(s.e,'info',return_value={'duration':30,'fps':25,'audio':True});self.info.start();self.addCleanup(self.info.stop)
        self.payload=dict(text=SCRIPT,source='source.mp4',references=['actor.png'],model='seedance-2.5',resolution='720p',seconds=30,context=20,ratio='16:9',assemble=True)
        self.calls=[]
    def create(self):
        job=s.production_prepare(self.p,self.payload);job.update(id='test-sequence',state='queued',created=1,assembly_file='assembled.mp4',pause_requested=False);s.production_write(self.p,job);return job
    def execute(self,submit=None,status=None,download=None,join=None):
        def fake_submit(key,path,prompt,seconds,res,direction,context,refs,voices,generate_audio,**kw):
            self.calls.append((path.name,[x.name for x in refs],prompt,res))
            return 'task-'+str(len(self.calls))
        def fake_download(key,tid,out):out.write_bytes(b'validated fake video');return out
        def fake_join(paths,out):out.write_bytes(b'joined');return out
        s.ACTIVE[self.p.name]='test-sequence'
        with patch.object(s.e,'submit_extension',side_effect=submit or fake_submit),patch.object(s.e,'status',side_effect=status or (lambda *a:{'status':'done'})),patch.object(s.e,'download',side_effect=download or fake_download),patch.object(s.e,'copy_join',side_effect=join or fake_join):
            s.production_worker(self.p,'test-sequence')
        return s.production_read(self.p)
    def test_exact_native_extension_chain(self):
        self.create();job=self.execute()
        self.assertEqual(job['state'],'done',job.get('error'))
        self.assertEqual([x[0] for x in self.calls],['source.mp4','Clip 7.mp4','Clip 8.mp4'])
        self.assertTrue(all(x[1]==['actor.png'] for x in self.calls))
        self.assertTrue(all('FINAL ASSEMBLY' not in x[2] for x in self.calls))
        self.assertEqual([r['file'] for r in job['scenes']],['Clip 7.mp4','Clip 8.mp4','Clip 9.mp4'])
        self.assertTrue((self.p/'Media'/'assembled.mp4').is_file())
        self.assertAlmostEqual(job['spent_estimate'],job['estimated_cap'])
    def test_approval_and_source_required(self):
        with self.assertRaises(ValueError):s.production_action(self.p,'start',self.payload)
        with self.assertRaises(ValueError):s.production_prepare(self.p,dict(self.payload,source=None))
        with self.assertRaises(ValueError):s.production_prepare(self.p,dict(self.payload,references=[]))
        with self.assertRaises(ValueError):s.production_prepare(self.p,dict(self.payload,model='seedance-2.6'))
    def test_uncertain_submission_never_retried(self):
        self.create()
        job=self.execute(submit=lambda *a,**k:(_ for _ in ()).throw(TimeoutError('ambiguous')))
        self.assertEqual(job['state'],'uncertain')
        job=self.execute()
        self.assertEqual(job['state'],'uncertain');self.assertEqual(self.calls,[])
    def test_resume_existing_provider_task(self):
        job=self.create();row=job['scenes'][0];row.update(task_id='known-id',state='rendering',record={'task_id':'known-id','kind':'extension','clip_number':7,'source':'source.mp4'})
        job.update(state='rendering',spent_estimate=s.e.extension_estimate(20,30,'720p')[1]);s.production_write(self.p,job)
        job=self.execute();self.assertEqual(job['state'],'done',job.get('error'));self.assertEqual(len(self.calls),2);self.assertEqual(self.calls[0][0],'Clip 7.mp4')
    def test_provider_failure_stops_chain(self):
        self.create();job=self.execute(status=lambda *a:{'status':'failed'})
        self.assertEqual(job['state'],'failed');self.assertEqual(len(self.calls),1)
        self.assertEqual(job['scenes'][1]['state'],'pending')
    def test_pause_queue_and_resume(self):
        job=self.create();job['pause_requested']=True;s.production_write(self.p,job);job=self.execute();self.assertEqual(job['state'],'paused');self.assertEqual(len(self.calls),0)
        s.production_action(self.p,'queue',{'id':job['id'],'text':'Keep the original piano score.','resolution':'480p'})
        with self.assertRaises(ValueError):s.production_action(self.p,'queue',{'id':job['id'],'resolution':'1080p'})
        job=s.production_read(self.p);job.update(state='queued');s.production_write(self.p,job);job=self.execute()
        self.assertEqual(job['state'],'done',job.get('error'));self.assertTrue(all(x[3]=='480p' and 'Keep the original piano score.' in x[2] for x in self.calls))
    def test_assembly_failure_does_not_regenerate(self):
        self.create();job=self.execute(join=lambda *a:(_ for _ in ()).throw(ValueError('Incompatible video streams')))
        self.assertEqual(job['state'],'assembly_failed')
        self.assertEqual(len(self.calls),3);job.update(state='queued');s.production_write(self.p,job);job=self.execute()
        self.assertEqual(job['state'],'done');self.assertEqual(len(self.calls),3)
    def test_catalogue(self):
        s.remember(self.p,'Actor',['actor.png']);self.assertEqual(s.production_catalog(self.p),{'Actor':['actor.png']})
if __name__=='__main__':unittest.main()
