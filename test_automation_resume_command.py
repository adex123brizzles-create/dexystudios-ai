"""Credit-free deterministic Director resume commands."""
import json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('DEXY_DATA_DIR',tempfile.mkdtemp(prefix='dexy-resume-command-'))
import studio_web as s

class ResumeCommandTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.p=Path(self.temp.name)
        for folder in ('Media','Voices'):(self.p/folder).mkdir()
        self.job={'id':'saved-job','state':'paused','scenes':[{'number':30,'state':'done','file':'Clip 30.mp4','task_id':'old'},{'number':31,'state':'pending'}],'spent_estimate':5.88,'estimated_cap':100,'pause_requested':False}
        s.production_write(self.p,self.job)
    def test_exact_intent_only(self):
        for phrase in ('Continue automation','continue the automation.','Please resume automation','resume','continue production please'):
            self.assertTrue(s.automation_resume_command({'mode':'director','text':phrase}))
        for phrase in ('How can I continue automation?','Do not continue automation','CLIP 31: Continue automation','Continue automation and generate 5 new clips'):
            self.assertFalse(s.automation_resume_command({'mode':'director','text':phrase}))
    def test_continue_resumes_saved_queue_and_duplicate_is_noop(self):
        with patch.object(s,'production_start_worker') as start,patch.object(s,'director_request') as ai:
            result=s.resume_saved_automation(self.p,'Continue automation')
            self.assertIn('Clip 31',result['chat_reply']['text'])
            self.assertIn('already running',s.resume_saved_automation(self.p,'Continue automation')['chat_reply']['text'])
            start.assert_called_once();ai.assert_not_called()
        live=s.production_read(self.p)
        self.assertEqual(live['scenes'],self.job['scenes'])
        self.assertEqual(live['estimated_cap'],100)
        self.assertEqual(live['spent_estimate'],5.88)
    def test_uncertain_never_submits(self):
        self.job['state']='uncertain';s.production_write(self.p,self.job)
        with patch.object(s,'production_start_worker') as start:
            self.assertIn('unresolved',s.resume_saved_automation(self.p,'Continue automation')['chat_reply']['text'])
            start.assert_not_called()
    def test_completed_not_rebuilt(self):
        self.job['state']='done';s.production_write(self.p,self.job)
        with patch.object(s,'director_auto_plan') as plan:
            self.assertIn('no unfinished',s.resume_saved_automation(self.p,'Continue automation')['chat_reply']['text'])
            plan.assert_not_called()
    def test_autofilm_resume_routes_to_existing_job(self):
        self.job['state']='done';s.production_write(self.p,self.job)
        job={'id':'auto','state':'paused','scenes':[]}
        with patch.object(s.AUTOFILM,'read',return_value=job),patch.object(s.AUTOFILM,'action',return_value=dict(job,state='running')) as action:
            self.assertIn('resumed',s.resume_saved_automation(self.p,'Continue automation')['chat_reply']['text'])
            action.assert_called_once_with(self.p,'resume',{'id':'auto'})
    def test_detached_receipt_retry_reuses_same_result(self):
        req={'mode':'director','text':'Continue automation','files':[],'project_id':s.project_identity(self.p),'request_id':'a'*32}
        with patch.object(s,'production_start_worker') as start:
            first=s.start_chat_run(self.p,req)
            second=s.start_chat_run(self.p,req)
            self.assertEqual(first,second)
            self.assertEqual(first['state'],'final')
            start.assert_called_once()
        self.assertEqual(len(s.e.read_chat(self.p)),2)
    def test_two_queues_are_not_automatically_selected(self):
        with patch.object(s.AUTOFILM,'read',return_value={'id':'auto','state':'paused'}),patch.object(s,'production_start_worker') as start:
            self.assertIn('Two unfinished',s.resume_saved_automation(self.p,'Continue automation')['chat_reply']['text'])
            start.assert_not_called()
if __name__=='__main__':unittest.main()
