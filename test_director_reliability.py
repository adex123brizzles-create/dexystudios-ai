"""Credit-free regression tests. All model responses and media calls are mocked."""
import json, tempfile, unittest, wave, struct
from pathlib import Path
from unittest.mock import patch
import os
os.environ.setdefault('DEXY_DATA_DIR',tempfile.mkdtemp(prefix='dexy-reliability-'))
import studio_web as s

class ReliabilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name)
        for folder in ('Media','Voices'):(self.p/folder).mkdir()
        self.ctx=dict(first=30,end=229,saved_scenes={n:f'CLIP {n} [NEW]\nDexy walks onward. '+('Exact dialogue and action. '*20) for n in range(30,230)},request='Stop permanently at clip 229.',historical_clips=[],conversation=[])
        self.calls=[]
    def plan_response(self,req,*args):
        data=json.loads(req['messages'][1]['content'][0]['text'])
        self.calls.append(data['first'])
        self.assertLessEqual(len(data['saved_scenes']),5)
        self.assertLess(len(json.dumps(data)),15000)
        return json.dumps({'scenes':[{'number':n,'mode':'new','prompt':'','seconds':30,'speakers':[]} for n in range(data['first'],data['end']+1)],'new_references':[]})
    def test_200_clip_batches_and_checkpoint_reuse(self):
        with patch.object(s,'director_request',side_effect=self.plan_response):
            result=s.director_auto_batches(self.ctx,'Plan',[],project_dir=self.p)
        self.assertEqual([x['number'] for x in result['scenes']],list(range(30,230)))
        self.assertEqual(len(self.calls),40)
        with patch.object(s,'director_request',side_effect=AssertionError('already planned')) as request:
            self.assertEqual(s.director_auto_batches(self.ctx,'Plan',[],project_dir=self.p),result)
            request.assert_not_called()
    def test_invalid_batch_repairs_and_resume_skips_completed_batches(self):
        ctx=dict(self.ctx,end=39,saved_scenes={n:self.ctx['saved_scenes'][n] for n in range(30,40)})
        def interrupted(req,*args):
            data=json.loads(req['messages'][1]['content'][0]['text'])
            if data['first']==35:return '{"scenes":['
            return self.plan_response(req,*args)
        with patch.object(s,'director_request',side_effect=interrupted) as request:
            with self.assertRaisesRegex(ValueError,'Planning paused at batch 2/2'):
                s.director_auto_batches(ctx,'Plan',[],project_dir=self.p)
            self.assertEqual(request.call_count,3)
        with patch.object(s,'director_request',side_effect=self.plan_response) as request:
            result=s.director_auto_batches(ctx,'Plan',[],project_dir=self.p)
            self.assertEqual(request.call_count,1)
        self.assertEqual(len(result['scenes']),10)
    def test_invalid_then_repaired(self):
        ctx=dict(self.ctx,end=34)
        with patch.object(s,'director_request',side_effect=['bad JSON',json.dumps({'scenes':[{'number':n,'mode':'new','seconds':30} for n in range(30,35)]})]) as request:
            self.assertEqual(len(s.director_auto_batches(ctx,'Plan',[],project_dir=self.p)['scenes']),5)
            self.assertEqual(request.call_count,2)
    def test_large_script_allowed_only_in_director(self):
        script='\n\n'.join(self.ctx['saved_scenes'].values())
        self.assertGreater(len(script),60000)
        self.assertEqual(s.validate_chat_message({'text':script,'mode':'director'})[0],script.strip())
        with self.assertRaises(ValueError):s.validate_chat_message({'text':script,'mode':'local'})
        self.assertEqual(len(s.project_script_index([{'role':'user','text':script}])['clips']),200)
        s.e.save_chat(self.p,[{'role':'user','text':script}])
        self.assertEqual(s.e.read_chat(self.p)[0]['text'],script)
    def test_before_provider_failure_rolls_back_reserved_estimate(self):
        job={'spent_estimate':5.88,'state':'submitting','scenes':[{'number':30,'state':'submitting','estimate':5.88,'submission_stage':'preflight'}]}
        s.production_interrupted_submission(job,'Invalid local WAV')
        self.assertEqual(job['state'],'paused')
        self.assertEqual(job['spent_estimate'],0)
        self.assertEqual(job['scenes'][0]['state'],'pending')
    def test_provider_timeout_never_reclassified(self):
        job={'spent_estimate':5.88,'state':'submitting','scenes':[{'number':30,'state':'submitting','estimate':5.88,'submission_stage':'provider'}]}
        s.production_interrupted_submission(job,'timeout')
        self.assertEqual(job['state'],'uncertain')
        self.assertEqual(job['spent_estimate'],5.88)
    def test_engine_marks_preflight_before_upload_and_provider_post(self):
        stages=[]; receipt={'_checkpoint':stages.append}
        with patch.object(s.e,'argo_upload',side_effect=ValueError('bad upload')),patch.object(s.e,'api') as api:
            with self.assertRaises(ValueError):s.e.submit('offline','seedance-2.5','Exact script',30,'720p','16:9',[self.p/'photo.png'],'reference',receipt=receipt)
            api.assert_not_called()
        self.assertEqual(stages,['preflight'])
        stages.clear()
        with patch.object(s.e,'api',return_value={'request_id':'test'}) as api:
            self.assertEqual(s.e.submit('offline','seedance-2.5','Exact script',30,'720p','16:9',[],'reference',receipt=receipt),'test')
        self.assertEqual(stages,['preflight','provider'])
    def test_legacy_uncertain_text_is_safe_but_media_is_not(self):
        job={'state':'uncertain','phase':'outline','inflight':{'kind':'planning','at':1},'spent_estimate':0,'text_calls':1}
        s.af.AutoFilm.pause_text_request(job)
        self.assertEqual(job['state'],'paused')
        self.assertIsNone(job['inflight'])
        self.assertEqual(job['interrupted_analysis'][0]['request']['kind'],'planning')
    def test_uncertain_job_cannot_be_cancelled_to_retry(self):
        s.production_write(self.p,{'id':'one','state':'uncertain','scenes':[]})
        with self.assertRaisesRegex(ValueError,'unresolved'):
            s.production_action(self.p,'cancel',{'id':'one','confirm':True})
    def test_saved_reference_receipt_recovered_without_charge(self):
        from PIL import Image
        basename='reference_recovery_'+'a'*24
        Image.new('RGB',(16,16)).save(self.p/'Media'/(basename+'.png'))
        ref={'name':'Room','model':'gpt-image-2','recovery_basename':basename,'submission_stage':'provider'}
        job={'state':'submitting','spent_estimate':.015,'new_references':[ref],'scenes':[]}
        with patch.object(s,'remember') as remember:
            self.assertTrue(s.production_recover_reference(self.p,job))
            remember.assert_called_once()
        self.assertEqual(ref['file'],basename+'.png')
        self.assertEqual(job['spent_estimate'],.015)
        self.assertEqual(job['state'],'queued')
    def test_missing_image_receipt_never_resubmitted(self):
        ref={'name':'Room','model':'gpt-image-2','recovery_basename':'reference_recovery_'+'b'*24,'submission_stage':'provider'}
        job={'state':'submitting','spent_estimate':.015,'new_references':[ref],'scenes':[]}
        self.assertFalse(s.production_recover_reference(self.p,job))
        s.production_interrupted_submission(job,'timeout')
        self.assertEqual(job['state'],'uncertain')
        self.assertEqual(job['spent_estimate'],.015)
    def test_safe_restart_resumes_and_preserves_intentional_pause(self):
        job={'id':'test','state':'rendering','scenes':[{'task_id':'known-task','state':'rendering'}]}
        with patch.object(s,'project_names',return_value=['sample']),patch.object(s,'project',return_value=self.p),patch.object(s,'production_read',return_value=job),patch.object(s,'production_start_worker') as start:
            s.production_recover()
            start.assert_called_once_with(self.p,job)
            job['state']='paused'
            start.reset_mock()
            s.production_recover()
            start.assert_not_called()
    def test_200_clip_bound(self):
        self.assertEqual(s.director_auto_bounds('Generate clips 30 through 229',30,self.ctx['saved_scenes']),229)
        with self.assertRaises(ValueError):s.director_auto_bounds('Generate clips 30 through 230',30,{})
if __name__=='__main__':unittest.main()
