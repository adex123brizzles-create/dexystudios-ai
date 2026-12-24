"""Offline recovery and real local stitching checks; never call a paid provider."""
import os, json, tempfile, threading, unittest, subprocess, hashlib
from pathlib import Path
from unittest.mock import patch, Mock
from http.server import ThreadingHTTPServer
import requests
_tmp=tempfile.TemporaryDirectory()
os.environ.setdefault('DEXY_DATA_DIR',str(Path(_tmp.name)/'projects'))
import studio_web as s
import engine as e

REPLY='{"message":"Ready","action":"chat"}'
def response(events=None,body=None):
    r=Mock()
    r.status_code=200; r.ok=True
    r.headers={'Content-Type':'text/event-stream' if events is not None else 'application/json'}
    r.iter_lines.return_value=[b'data: '+json.dumps(x).encode() for x in events or []]
    r.json.return_value=body
    r.__enter__=Mock(return_value=r);r.__exit__=Mock(return_value=False)
    return r
def request():
    return {'model':s.FAST_CHAT_MODEL,'messages':[{'role':'user','content':'Discuss my film'}],'max_completion_tokens':100}
def error(code='server_error'):
    return {'error':{'code':code},'type':'error'}

class RecoveryTests(unittest.TestCase):
    def test_explicit_empty_error_recovers_once_with_buffered_text(self):
        emitted=[]
        with patch.object(e.requests,'post',side_effect=[response([error()]),response(body={'choices':[{'message':{'content':REPLY}}]})]) as post:
            self.assertEqual(s.director_request(request(),'test',5,emitted.append),REPLY)
            self.assertEqual(post.call_count,2)
            self.assertTrue(post.call_args_list[0].kwargs['json']['stream'])
            self.assertFalse(post.call_args_list[1].kwargs['json']['stream'])
            self.assertEqual(emitted,['Ready'])
    def test_no_retry_after_partial_or_permanent_error(self):
        delta={'choices':[{'index':0,'delta':{'content':'{"message":"Partial'}}]}
        for events in ([delta,error()],[error('insufficient_quota')],[error('invalid_api_key')]):
            with self.subTest(events=events),patch.object(e.requests,'post',return_value=response(events)) as post:
                with self.assertRaises(RuntimeError):s.director_request(request(),'test',5,lambda x:None)
                self.assertEqual(post.call_count,1)
    def test_no_retry_ambiguous_eof(self):
        with patch.object(e.requests,'post',return_value=response([])) as post:
            with self.assertRaisesRegex(RuntimeError,'ended early'):s.director_request(request(),'test',5,lambda x:None)
            self.assertEqual(post.call_count,1)
    def test_empty_rate_limit_uses_one_alternate_model(self):
        for first in (response([error('model_rate_limit_exceeded')]),response(body={'error':{'code':'model_rate_limit_exceeded'}})):
            if first.headers['Content-Type']=='application/json':
                first.status_code=429;first.ok=False
            second=response(body={'choices':[{'message':{'content':REPLY}}]})
            with self.subTest(first=first.headers),patch.object(e.requests,'post',side_effect=[first,second]) as post:
                self.assertEqual(s.director_request(request(),'test',5,lambda x:None),REPLY)
                self.assertEqual(post.call_count,2)
                self.assertEqual(post.call_args_list[0].kwargs['json']['model'],s.FAST_CHAT_MODEL)
                self.assertEqual(post.call_args_list[1].kwargs['json']['model'],s.FALLBACK_CHAT_MODEL)
    def test_rate_limit_does_not_cycle_or_ignore_cooldown(self):
        limited=response([error('model_rate_limit_exceeded')])
        with patch.object(e.requests,'post',side_effect=[limited,limited]) as post:
            with self.assertRaisesRegex(RuntimeError,'rate-limiting'):s.director_request(request(),'test',5,lambda x:None)
            self.assertEqual(post.call_count,2)
        cool=response([error('rate_limit_exceeded')]);cool.headers['Retry-After']='60'
        account=response([{'type':'error','error':{'code':'rate_limit_exceeded','message':'Account-wide rate limit'}}])
        partial=response([{'choices':[{'index':0,'delta':{'content':'{"message":"Partial'}}]},error('rate_limit_exceeded')])
        for r in (cool,account,partial,response([error('rate_limit_exceeded')])):
            with self.subTest(headers=r.headers),patch.object(e.requests,'post',return_value=r) as post:
                with self.assertRaisesRegex(RuntimeError,'rate-limiting'):s.director_request(request(),'test',5,lambda x:None)
                self.assertEqual(post.call_count,1)
    def test_empty_sse_event_is_ignored(self):
        r=response([{'choices':[{'index':0,'delta':{'content':REPLY},'finish_reason':'stop'}]}])
        r.iter_lines.return_value.insert(0,b'data: ')
        with patch.object(e.requests,'post',return_value=r):
            self.assertEqual(s.director_request(request(),'test',5,lambda x:None),REPLY)
    def test_invalid_provider_json_reports_request_reference(self):
        r=response(body=None);r.headers['X-Client-Request-ID']='req-test-123'
        r.json.side_effect=ValueError('Expecting value: line 1 column 1 (char 0)')
        with patch.object(e.requests,'post',return_value=r) as post:
            with self.assertRaisesRegex(RuntimeError,'req-test-123'):s.director_request(request(),'test',5)
            self.assertEqual(post.call_count,1)
    def test_director_plain_text_becomes_chat_only(self):
        self.assertEqual(s.parse_director_plan_output('Let Bayo finish his question first.')['action'],'chat')
        self.assertEqual(s.parse_director_plan_output(REPLY)['message'],'Ready')
        with self.assertRaisesRegex(RuntimeError,'invalid plan'):s.parse_director_plan_output('{"message":')
        with self.assertRaises(RuntimeError):s.parse_director_plan_output('<html>proxy error</html>')
    def test_normal_stream(self):
        events=[{'choices':[{'index':0,'delta':{'content':REPLY},'finish_reason':None}]},{'choices':[{'index':0,'delta':{},'finish_reason':'stop'}]}]
        with patch.object(e.requests,'post',return_value=response(events)) as post:
            self.assertEqual(s.director_request(request(),'test',5,lambda x:None),REPLY)
            self.assertEqual(post.call_count,1)

class StitchTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.old_root=s.ROOT
        s.ROOT=Path(self.temp.name)/'projects';s.ROOT.mkdir()
        s.PENDING.clear()
        self.p=s.project('Test film',True)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
        self.base='http://127.0.0.1:'+str(self.server.server_port)
    def tearDown(self):
        self.server.shutdown();self.server.server_close()
        s.PENDING.clear();s.ROOT=self.old_root;self.temp.cleanup()
    def post(self,path,**body):
        r=requests.post(self.base+'/studio-api/'+path,json={'project':self.p.name,**body},headers={'X-Dexy-Request':'1'},timeout=30)
        self.assertEqual(r.status_code,200,r.text)
        return r.json()
    def wait_assembly(self):
        import time
        for _ in range(300):
            if self.p.name not in s.ACTIVE:break
            time.sleep(.02)
        self.assertNotIn(self.p.name,s.ACTIVE)
        self.assertEqual(s.ASSEMBLY_PROGRESS[s.project_identity(self.p)]['state'],'done')
    def test_secure_download_exact_file_expiry_revocation_and_gateway_isolation(self):
        path=self.p/'Media'/'movie.mp4';path.write_bytes(b'0123456789')
        (self.p/'Media'/'other.mp4').write_bytes(b'other secret')
        body={'project_id':s.project_identity(self.p),'file':path.name}
        gateway={'X-Dexy-Share-Gateway':'1'}
        def download(url,headers=None):
            return requests.get(self.base+url,headers=gateway if headers is None else headers,timeout=2)
        link=self.post('secure-share/create',**body,hours=1,confirm=True)
        self.assertTrue(link['active'])
        self.assertEqual(download(link['path']).content,b'0123456789')
        r=download(link['path'],dict(gateway,Range='bytes=2-5'))
        self.assertEqual((r.status_code,r.content),(206,b'2345'))
        self.assertEqual(download(link['path'],{}).status_code,404)
        self.assertEqual(download(link['path']+'?file=other.mp4').status_code,404)
        self.assertEqual(download('/studio-api/state').status_code,404)
        self.assertEqual(download('/studio-api/media?project=Test%20film&file=other.mp4').status_code,404)
        self.assertEqual(requests.post(self.base+'/studio-api/secure-share/create',headers=dict(gateway,**{'X-Dexy-Request':'1'}),json=body,timeout=2).status_code,404)
        self.assertNotIn(link['path'].split('/')[-1],s.share_registry().read_text())
        self.assertTrue(self.post('secure-share/status',**body)['active'])
        rotated=self.post('secure-share/create',**body,hours=6,confirm=True)
        self.assertEqual(download(link['path']).status_code,404)
        self.assertEqual(download(rotated['path']).status_code,200)
        self.post('secure-share/revoke',**body,confirm=True)
        self.assertEqual(download(rotated['path']).status_code,404)
        expiring=self.post('secure-share/create',**body,hours=1,confirm=True)
        with patch.object(s.time,'time',return_value=expiring['expires']+1):
            self.assertEqual(download(expiring['path']).status_code,404)
        replaced=self.post('secure-share/create',**body,hours=1,confirm=True)
        path.write_bytes(b'abcdefghij')
        self.assertEqual(download(replaced['path']).status_code,404)
        self.assertEqual(path.read_bytes(),b'abcdefghij')
        self.assertEqual((self.p/'Media'/'other.mp4').read_bytes(),b'other secret')

    def test_director_http_stream_recovers_and_saves_reply(self):
        events=[error()]
        recovered=response(body={'choices':[{'message':{'content':REPLY}}]})
        with patch.dict(s.KEYS,{'argo':'test'}),patch.object(e.requests,'post',side_effect=[response(events),recovered]) as provider:
            r=requests.Session().post(self.base+'/studio-api/chat',json={'project':self.p.name,'text':'Please discuss the story structure','files':[],'mode':'director','stream':True},headers={'X-Dexy-Request':'1'},timeout=20)
        self.assertEqual(r.status_code,200)
        self.assertIn('text/event-stream',r.headers['Content-Type'])
        packets=[json.loads(line[5:]) for line in r.text.splitlines() if line.startswith('data:')]
        self.assertEqual(packets[-1]['type'],'final')
        self.assertTrue(packets[-1]['result']['ok'],packets)
        self.assertEqual(e.read_chat(self.p)[-1]['text'],'Ready')
        self.assertEqual(provider.call_count,2)
    def test_detached_director_request_reconnect_and_idempotency(self):
        import time
        ident='a'*32
        body={'project':self.p.name,'text':'Please discuss the story structure','files':[],'mode':'director','request_id':ident}
        headers={'X-Dexy-Request':'1'}
        entered=threading.Event();release=threading.Event()
        def slow(*args,**kwargs):
            entered.set();release.wait(8);return {'action':'chat','message':'Ready','references':[]}
        with patch.dict(s.KEYS,{'argo':'test'}),patch.object(s,'director_plan',side_effect=slow) as director:
            submit=self.base+'/studio-api/chat-run'
            status=submit+'?project='+self.p.name.replace(' ','%20')+'&request_id='+ident
            try:
                first=requests.post(submit,json=body,headers=headers,timeout=2)
                self.assertEqual(first.status_code,202);self.assertEqual(first.json()['state'],'running')
                self.assertTrue(entered.wait(2))
                duplicate=requests.post(submit,json=body,headers=headers,timeout=2)
                self.assertEqual(duplicate.status_code,202);self.assertEqual(duplicate.json()['state'],'running')
                conflict=requests.post(submit,json=dict(body,text='different message'),headers=headers,timeout=2)
                self.assertEqual(conflict.status_code,400)
                self.assertEqual(requests.get(status,headers=headers,timeout=2).json()['state'],'running')
                release.set()
                for _ in range(50):
                    receipt=requests.get(status,headers=headers,timeout=2).json()
                    if receipt['state']=='final':break
                    time.sleep(.05)
                self.assertEqual(receipt['state'],'final')
                self.assertTrue(receipt['result']['ok'])
                self.assertEqual(director.call_count,1)
                self.assertEqual(e.read_chat(self.p)[-1]['text'],'Ready')
                self.assertEqual(requests.post(submit,json=body,headers=headers,timeout=2).json()['state'],'final')
                self.assertEqual(director.call_count,1)
            finally:release.set()

    def test_detached_director_buffered_plain_text_conversation(self):
        import time
        ident='b'*32
        body={'project':self.p.name,'text':'Please discuss the story structure','files':[],'mode':'director','request_id':ident}
        headers={'X-Dexy-Request':'1'}
        provider=response(body={'choices':[{'message':{'content':'Let Bayo finish his question first.'},'finish_reason':'stop'}]})
        client=requests.Session()
        with patch.dict(s.KEYS,{'argo':'test'}),patch.object(e.requests,'post',return_value=provider) as post:
            submit=self.base+'/studio-api/chat-run'
            status=submit+'?project='+self.p.name.replace(' ','%20')+'&request_id='+ident
            receipt=client.post(submit,json=body,headers=headers,timeout=2)
            self.assertEqual(receipt.status_code,202)
            for _ in range(50):
                result=client.get(status,headers=headers,timeout=2).json()
                if result['state']=='final':break
                time.sleep(.05)
            self.assertEqual(result['state'],'final')
            self.assertTrue(result['result']['ok'],result)
            self.assertEqual(e.read_chat(self.p)[-1]['text'],'Let Bayo finish his question first.')
            self.assertEqual(post.call_count,1)
            self.assertFalse(post.call_args.kwargs['json']['stream'])
    def test_stitch_right_takes_through_http_and_preserve_sources(self):
        clip_names=['a.mp4','b.mp4','retake.mp4']
        for name,color in zip(clip_names,['red','blue','green']):
            subprocess.run([e.FF,'-hide_banner','-loglevel','error','-f','lavfi','-i','color=c='+color+':s=320x240:r=25:d=1','-c:v','libx264','-pix_fmt','yuv420p','-y',str(self.p/'Media'/name)],check=True)
        digests={name:hashlib.sha256((self.p/'Media'/name).read_bytes()).hexdigest() for name in clip_names}
        for name,num in zip(clip_names,[1,2,1]):
            task=self.post('register-take',file=name,clip_number=num,confirm=True)['task']
            self.post('take-review',task=task,decision='rejected' if name=='retake.mp4' else 'approved',confirm=True)
        with patch.object(s,'director_plan',side_effect=AssertionError('stitch should be local')):
            self.post('chat',text='Can you stitch the right takes together for me?',files=[],mode='director',stream=True)
            review=e.read_chat(self.p)[-1]
            self.assertEqual(review['join_review'],clip_names[:2])
            self.post('action',token=review['approval'],approve=True)
            self.wait_assembly()
        item=e.read_chat(self.p)[-1]
        self.assertEqual(item['assembly_sources'],clip_names[:2])
        out=self.p/'Media'/item['outputs'][0]
        self.assertAlmostEqual(e.info(out)['duration'],2,delta=.15)
        self.assertEqual(e.stream_signature(out),e.stream_signature(self.p/'Media'/'a.mp4'))
        for name,digest in digests.items():
            self.assertEqual(hashlib.sha256((self.p/'Media'/name).read_bytes()).hexdigest(),digest)

    def test_bulk_stitch_commands_and_button(self):
        names=['Clip 1.mp4','Clip 2.mp4','Clip 3.mp4']
        for name,color in zip(names,['red','blue','green']):
            subprocess.run([e.FF,'-hide_banner','-loglevel','error','-f','lavfi','-i','color=c='+color+':s=320x240:r=25:d=1','-c:v','libx264','-pix_fmt','yuv420p','-y',str(self.p/'Media'/name)],check=True)
        for n,name in enumerate(names,1):self.post('register-take',file=name,clip_number=n,confirm=True)
        digests={name:hashlib.sha256((self.p/'Media'/name).read_bytes()).hexdigest() for name in names}
        with patch.object(s,'director_plan',side_effect=AssertionError('stitch must be local')):
            for command in ('Stich all','Stitch all','Join all clips','I approve all clips'):
                self.post('chat',text=command,files=[],mode='director')
                review=e.read_chat(self.p)[-1]
                self.assertEqual(review['join_review'],names)
                self.assertTrue(review['bulk_join'])
                self.assertFalse(s.take_reviews(self.p)['approved'])
            self.post('action',token=review['approval'],approve=True,approval_text='I approve all clips')
            self.wait_assembly()
        item=e.read_chat(self.p)[-1]
        self.assertEqual(item['assembly_sources'],names)
        self.assertEqual(len(s.take_reviews(self.p)['approved']),3)
        self.assertAlmostEqual(e.info(self.p/'Media'/item['outputs'][0])['duration'],3,delta=.15)
        self.assertEqual(e.stream_signature(self.p/'Media'/item['outputs'][0]),e.stream_signature(self.p/'Media'/names[0]))
        for name,digest in digests.items():self.assertEqual(hashlib.sha256((self.p/'Media'/name).read_bytes()).hexdigest(),digest)

    def test_bulk_stitch_ambiguous_take_blocks_review(self):
        for name,n in [('a.mp4',1),('a-retake.mp4',1),('b.mp4',2)]:
            (self.p/'Media'/name).write_bytes(b'test')
            self.post('register-take',file=name,clip_number=n,confirm=True)
        with patch.object(s,'director_plan',side_effect=AssertionError('stitch must be local')):
            self.post('chat',text='Stitch all',files=[],mode='director')
        review=e.read_chat(self.p)[-1]
        self.assertNotIn('approval',review)
        self.assertIn('Clip 1',review['text'])
        self.assertFalse(s.take_reviews(self.p)['approved'])

    def test_single_take_button_and_chat_preserve_multiple_and_rejected(self):
        tasks={}
        for name,n in [('single.mp4',30),('a.mp4',31),('b.mp4',31),('rejected.mp4',32),('approved.mp4',33),('missing.mp4',34),('empty.mp4',35)]:
            (self.p/'Media'/name).write_bytes(b'test' if n!=35 else b'')
            tasks[name]=self.post('register-take',file=name,clip_number=n,confirm=True)['task']
        self.post('take-review',task=tasks['rejected.mp4'],decision='rejected',confirm=True)
        self.post('take-review',task=tasks['approved.mp4'],decision='approved',confirm=True)
        (self.p/'Media'/'missing.mp4').unlink()
        original={x.name:x.read_bytes() for x in (self.p/'Media').iterdir()}
        other=s.project('Other movie',True)
        (other/'Media'/'other.mp4').write_bytes(b'other')
        s.register_local_take(other,30,'other.mp4')
        with patch.object(s,'director_plan',side_effect=AssertionError('Must not call AI')):
            result=self.post('approve-single-takes',confirm=True)
            self.assertEqual(result['approved'],[30]);self.assertEqual(result['multiple'],[31])
            self.assertEqual(result['unavailable'],[32,34,35]);self.assertEqual(result['already_approved'],[33])
            self.assertEqual(s.take_reviews(self.p)['approved'],{'30':tasks['single.mp4'],'33':tasks['approved.mp4']})
            history=list(s.take_reviews(self.p)['history'])
            self.assertEqual(self.post('approve-single-takes',confirm=True)['approved'],[])
            self.assertEqual(s.take_reviews(self.p)['history'],history)
            (self.p/'Media'/'new.mp4').write_bytes(b'new')
            t=self.post('register-take',file='new.mp4',clip_number=36,confirm=True)['task']
            self.post('chat',text='Approve all single takes',files=[],mode='director')
            self.assertEqual(s.take_reviews(self.p)['approved']['36'],t)
        self.assertEqual(s.take_reviews(other)['approved'],{})
        self.assertEqual(s.take_reviews(self.p)['status'][tasks['rejected.mp4']],'rejected')
        for name,data in original.items():self.assertEqual((self.p/'Media'/name).read_bytes(),data)
        self.assertFalse(s.PENDING)

    def test_join_all_starts_at_available_takes_not_screenplay(self):
        for n in (18,19,20):
            name=f'clip{n}.mp4'
            (self.p/'Media'/name).write_bytes(b'local sample')
            s.register_local_take(self.p,n,name)
        s.approve_single_takes(self.p)
        # Simulate the project's older Hydra screenplay with unavailable
        # opening footage and further planned-but-not-yet-rendered clips.
        original=s.production_status
        def status_with_script(*args,**kwargs):
            result=original(*args,**kwargs)
            result['clips']=sorted(result['clips']+[{'clip':n,'state':'missing'} for n in list(range(1,18))+list(range(21,130))],key=lambda x:x['clip'])
            return result
        with patch.object(s,'production_status',side_effect=status_with_script):
            self.post('chat',text='Join all approved takes',files=[],mode='director')
            review=e.read_chat(self.p)[-1]
            self.assertEqual(review['join_review'],['clip18.mp4','clip19.mp4','clip20.mp4'])
            self.assertIn('Approved Clips 18–20',review['text'])
            (self.p/'Media'/'clip19.mp4').unlink()
            self.post('chat',text='Join all approved takes',files=[],mode='director')
            review=e.read_chat(self.p)[-1]
            self.assertIn('Clip 19: approved file is missing',review['text'])
            self.assertNotIn('approval',review)
            (self.p/'Media'/'clip18.mp4').unlink()
            self.post('chat',text='Join all approved takes',files=[],mode='director')
            self.assertIn('Clip 18: approved file is missing',e.read_chat(self.p)[-1]['text'])

    def test_feature_length_129_clips_background_join_and_missing_guard(self):
        import time
        self.assertEqual(s.numbered_join_request('Join approved Clips 1–129'),(1,129))
        self.assertEqual(s.numbered_join_request('Join approved Clips 1–200'),(1,200))
        with self.assertRaises(ValueError):s.numbered_join_request('Join approved Clips 1–201')
        paths=[]
        for n in range(1,130):
            name=f'clip{n:03}.mp4';path=self.p/'Media'/name;path.write_bytes(b'local sample')
            paths.append(path);s.register_local_take(self.p,n,name)
        result=s.approve_single_takes(self.p)
        self.assertEqual(result['approved'],list(range(1,130)))
        self.post('chat',text='Join all approved takes',files=[],mode='director')
        review=e.read_chat(self.p)[-1];self.assertEqual(review['join_review'],[p.name for p in paths])
        self.assertEqual(len(s.bulk_join_selection(self.p)[0]),129)
        entered=threading.Event();release=threading.Event()
        def copy_join(selected,out,progress=None):
            self.assertEqual(selected,paths);progress('Stitching footage',50,100);entered.set();release.wait(5);out.write_bytes(b'assembled');return out
        try:
            with patch.object(e,'copy_join',side_effect=copy_join):
                result=self.post('action',token=review['approval'],approve=True)
                self.assertTrue(result['assembly_started']);self.assertTrue(entered.wait(2))
                self.assertIn(self.p.name,s.ACTIVE)
                snapshot=requests.get(self.base+'/studio-api/state',headers={'X-Dexy-Request':'1'},params={'project':self.p.name},timeout=2)
                self.assertEqual(snapshot.status_code,200)
                self.assertEqual(snapshot.json()['assembly_progress']['phase'],'Stitching footage')
                self.assertEqual(snapshot.json()['assembly_progress']['done'],50)
                self.assertFalse(list((self.p/'Media').glob('joined*')))
                release.set()
                for _ in range(100):
                    if self.p.name not in s.ACTIVE:break
                    time.sleep(.02)
                self.assertNotIn(self.p.name,s.ACTIVE)
                self.assertEqual(s.ASSEMBLY_PROGRESS[s.project_identity(self.p)]['state'],'done')
                self.assertEqual(e.read_chat(self.p)[-1]['assembly_sources'],[p.name for p in paths])
                self.assertEqual(len(list((self.p/'Media').glob('joined*'))),1)
                self.assertTrue(all(p.read_bytes()==b'local sample' for p in paths))
        finally:release.set()
        paths[79].unlink()
        self.post('chat',text='Join all approved takes',files=[],mode='director')
        self.assertIn('Clip 80: approved file is missing',e.read_chat(self.p)[-1]['text'])
        self.assertNotIn('approval',e.read_chat(self.p)[-1])

    def test_bulk_stitch_changed_selection_blocks_execution(self):
        for name,n in [('a.mp4',1),('b.mp4',2)]:
            (self.p/'Media'/name).write_bytes(b'test')
            self.post('register-take',file=name,clip_number=n,confirm=True)
        self.post('chat',text='Stitch all',files=[],mode='director')
        review=e.read_chat(self.p)[-1]
        (self.p/'Media'/'retake.mp4').write_bytes(b'test')
        self.post('register-take',file='retake.mp4',clip_number=1,confirm=True)
        with patch.object(e,'chat_execute') as join:
            r=requests.post(self.base+'/studio-api/action',json={'project':self.p.name,'token':review['approval'],'approve':True},headers={'X-Dexy-Request':'1'},timeout=10)
        self.assertEqual(r.status_code,400);join.assert_not_called()

if __name__=='__main__':unittest.main()


