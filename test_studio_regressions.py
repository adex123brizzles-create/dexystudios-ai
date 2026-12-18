"""Regression tests for the Director and independent Library. No paid API calls."""
import json, tempfile, threading, time, unittest, os
from pathlib import Path
from unittest.mock import patch
import requests
from http.server import ThreadingHTTPServer
_tmp=tempfile.TemporaryDirectory()
os.environ['DEXY_DATA_DIR']=str(Path(_tmp.name)/'projects')
import studio_web as s
import engine as e

class StudioTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        path=Path(self.temp.name)
        s.ROOT=path/'projects';s.ROOT.mkdir()
        s.TRASH=path/'trash'
        s.PENDING.clear();s.ACTIVE.clear();s.CHAT_ACTIVE.clear()
        self.p=s.project('Film',True)
        self.other=s.project('Other',True)
        (self.p/'Media'/'dexy.jpg').write_bytes(b'test still')
        (self.p/'Media'/'gate.mp4').write_bytes(b'test video')
    def tearDown(self):
        self.temp.cleanup()
    def test_library_survives_trash_and_import(self):
        ident=s.trash_project(self.p)
        assets,warnings=s.global_library(s.project_names())
        self.assertFalse(warnings)
        found=next(a for a in assets if a['name']=='dexy.jpg')
        self.assertTrue(found['archived'])
        self.assertEqual(found['project'],'archive:'+ident)
        self.assertEqual(s.import_library_asset(self.other,found['project'],found['name']),'dexy.jpg')
        self.assertEqual(s.target(s.library_project(found['project']),'dexy.jpg').read_bytes(),b'test still')
        self.assertEqual(s.target(self.other,'dexy.jpg').read_bytes(),b'test still')
        s.restore_project(ident)
        self.assertTrue(s.target(s.project('Film'),'dexy.jpg').is_file())
    def test_director_cross_project_exact(self):
        (self.other/'Media'/'reference.png').write_bytes(b'other image')
        self.assertEqual(s.resolve_library_reference(self.p,'reference.png').read_bytes(),b'other image')
        self.assertTrue((self.other/'Media'/'reference.png').exists())
    def test_review_intent_requires_explicit_request(self):
        vid=s.target(self.p,'gate.mp4')
        for q in ['same references as before, just the prompt changed','ok','make it 15 seconds','change the dialogue','Can you use the same video reference?']:
            self.assertFalse(s.native_review_intent(q,[vid]),q)
        self.assertTrue(s.native_review_intent('Analyze the video and describe the dialogue',[vid]))
    def test_ordinary_chat_does_not_read_video(self):
        vid=s.target(self.p,'gate.mp4')
        with patch.object(s,'director_request',return_value='{"message":"Ready","action":"chat","references":[]}'),patch.object(s,'native_media_review',side_effect=AssertionError('unexpected Gemini')),patch.object(s,'append_visual_context',wraps=s.append_visual_context) as inspect:
            result=s.director_plan(self.p,'make it 15 seconds',[vid],[])
            self.assertEqual(result['action'],'chat')
            self.assertEqual(inspect.call_args.args[1],[])
    def test_cache_reuses_same_native_review(self):
        vid=s.target(self.p,'gate.mp4')
        msg={'action':'chat','message':'Review. **Media review:** gate.mp4','references':[]}
        with patch.object(s,'native_media_review',return_value=msg) as call:
            s.cached_native_review(self.p,[vid],'Analyze the video',{},None)
            result=s.cached_native_review(self.p,[vid],'Analyze the video',{},None)
            self.assertEqual(call.call_count,1)
            self.assertIn('saved media analysis',result['message'])
    def test_exact_reuse_duration_and_approval(self):
        old={'action':'extend','model':'seedance-2.5','seconds':30,'resolution':'480p','ratio':'16:9','source':'gate.mp4','direction':'forward','context':10,'input_mode':'reference','references':['dexy.jpg'],'prompt':'Old script','images':[]}
        h=[{'role':'assistant','text':'job','task_id':'task1','production':old}]
        wait=s.reuse_production(self.p,'Same references as before, just the prompt changed',h)
        self.assertTrue(wait['reuse_production'])
        with patch.object(e,'info',return_value={'duration':30,'audio':True}):
            item=s.reuse_production(self.p,'CLIP 18\nDURATION: 15 seconds.\nThe housekeeper screams and runs away.',h+[wait])
        plan=item['proposal']
        self.assertEqual(plan['seconds'],15)
        self.assertEqual(plan['source'],'gate.mp4')
        self.assertEqual(plan['references'],['dexy.jpg'])
        self.assertEqual(plan['prompt'],'CLIP 18\nDURATION: 15 seconds.\nThe housekeeper screams and runs away.')
        self.assertIn('Estimated media cost',item['text'])
        self.assertIn(item['approval'],s.PENDING)
        self.assertFalse(s.ACTIVE)
    def test_provider_receipt_counts(self):
        receipt={}
        with patch.object(e,'argo_upload',return_value={'url':'https://example.test/image'}),patch.object(e,'api',return_value={'request_id':'job1'}):
            tid=e.submit('fake','seedance-2.5','prompt',15,'480p','16:9',[s.target(self.p,'dexy.jpg')],'reference',receipt=receipt)
        self.assertEqual(tid,'job1')
        self.assertEqual(receipt['image_count'],1)
        self.assertEqual(receipt['video_count'],0)
        self.assertNotIn('url',json.dumps(receipt))
    def test_http_state_remains_available_during_chat(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        base=f'http://127.0.0.1:{server.server_port}'
        entered=threading.Event();release=threading.Event();response=[]
        def slow(*args,**kwargs):
            entered.set();release.wait(5);return {'action':'chat','message':'Finished','references':[]}
        def chat():
            response.append(requests.post(base+'/studio-api/chat',headers={'X-Dexy-Request':'1'},json={'project':'Film','text':'Please discuss the story','files':[],'mode':'director'},timeout=8).json())
        try:
            with patch.dict(s.KEYS,{'argo':'test'}),patch.object(s,'director_plan',side_effect=slow):
                thread=threading.Thread(target=chat);thread.start()
                self.assertTrue(entered.wait(2))
                self.assertEqual(requests.get(base+'/studio-api/state?project=Film',timeout=2).status_code,200)
                busy=requests.post(base+'/studio-api/delete-project',headers={'X-Dexy-Request':'1'},json={'project':'Film','confirm':True},timeout=2)
                self.assertEqual(busy.status_code,400)
                release.set();thread.join(6)
                self.assertTrue(response[0]['ok'])
                self.assertEqual(e.read_chat(self.p)[-1]['text'],'Finished')
        finally:
            release.set();server.shutdown();server.server_close()
if __name__=='__main__':unittest.main()
