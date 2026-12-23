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
        with self.assertRaisesRegex(ValueError,'not found in this project'):
            s.resolve_library_reference(self.p,'reference.png')
        self.assertEqual(s.retrieve_named_library_refs(self.p,'Use reference.png from Library',[]),[])
        self.assertFalse((self.p/'Media'/'reference.png').exists())
        self.assertEqual(s.import_library_asset(self.p,self.other.name,'reference.png'),'reference.png')
        self.assertEqual(s.resolve_library_reference(self.p,'reference.png').read_bytes(),b'other image')
        self.assertTrue((self.other/'Media'/'reference.png').exists())

    def test_same_title_projects_and_identical_filenames_are_isolated(self):
        old=s.fresh_project('Creature');new=s.fresh_project('Creature')
        self.assertNotEqual(old,new)
        self.assertNotEqual(s.project_identity(old),s.project_identity(new))
        self.assertEqual(new.name,'Creature 2')
        for n in range(1,6):
            name=f'Clip {n}.mp4';(old/'Media'/name).write_bytes(b'old clip')
            s.register_local_take(old,n,name)
        self.assertEqual(s.project_inventory(old)['saved_clip_numbers'],[1,2,3,4,5])
        self.assertEqual(s.project_inventory(new)['saved_clip_numbers'],[])
        self.assertEqual(s.project_inventory(new)['saved_video_count'],0)
        self.assertIn('0 saved numbered clips',s.inventory_answer(new)['text'])
        self.assertEqual(s.bulk_join_selection(new)[0],[])
        with self.assertRaisesRegex(ValueError,'not found in this project'):
            s.resolve_library_reference(new,'Clip 1.mp4')
        with self.assertRaisesRegex(ValueError,'project has changed'):
            s.require_project_identity(new,{'project_id':s.project_identity(old)})
        (new/'Media'/'Clip 1.mp4').write_bytes(b'new clip')
        self.assertEqual(s.resolve_library_reference(new,'Clip 1.mp4').read_bytes(),b'new clip')
        self.assertEqual(s.retrieve_named_library_refs(new,'Use Clip 1.mp4 from Library',[]),[new/'Media'/'Clip 1.mp4'])
        self.assertEqual((old/'Media'/'Clip 1.mp4').read_bytes(),b'old clip')
        ident=s.project_identity(new);renamed=s.rename_project(new,'Creature final')
        self.assertEqual(s.project_identity(s.project(renamed)),ident)

    def test_fresh_project_does_not_reuse_archived_or_case_variant_title(self):
        p=s.fresh_project('Creature')
        archived=s.trash_project(p)
        new=s.fresh_project('creature')
        self.assertEqual(new.name,'creature 2')
        restored=s.project(s.restore_project(archived))
        self.assertNotEqual(s.project_identity(restored),s.project_identity(new))

    def test_director_context_excludes_other_project_clips(self):
        (self.other/'Media'/'Clip 1.mp4').write_bytes(b'other video')
        s.register_local_take(self.other,1,'Clip 1.mp4')
        with patch.object(s,'director_request',return_value='{"message":"Ready","action":"chat","references":[]}') as call:
            s.director_plan(self.p,'Which scene and clips are saved?',[],[])
        payload=json.dumps(call.call_args.args[0],ensure_ascii=False)
        self.assertNotIn('Clip 1.mp4',payload)
        self.assertNotIn('shared_library',payload)
        self.assertIn('active_project',payload)
        self.assertIn(s.project_identity(self.p),payload)

    def test_http_new_same_title_and_missing_project_never_open_old_project(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        base=f'http://127.0.0.1:{server.server_port}/studio-api/'
        headers={'X-Dexy-Request':'1'}
        try:
            a=requests.post(base+'project',json={'project':'Same title'},headers=headers,timeout=10).json()
            old=s.project(a['project'])
            for n in range(1,6):
                name=f'Clip {n}.mp4';(old/'Media'/name).write_bytes(b'old')
                s.register_local_take(old,n,name)
            b=requests.post(base+'project',json={'project':'Same title'},headers=headers,timeout=10).json()
            self.assertNotEqual(a['project'],b['project']);self.assertNotEqual(a['project_id'],b['project_id'])
            state=requests.get(base+'state',params={'project':b['project']},headers=headers,timeout=10).json()
            self.assertEqual(state['files'],[]);self.assertEqual(state['jobs'],{});self.assertEqual(state['history'],[])
            missing=requests.get(base+'state',params={'project':'unknown project'},headers=headers,timeout=10).json()
            self.assertIsNone(missing['project']);self.assertEqual(missing['files'],[])
            with patch.object(s,'director_plan',side_effect=AssertionError('inventory is local')):
                reply=requests.post(base+'chat',json={'project':b['project'],'project_id':b['project_id'],'mode':'director','text':'How many clips do you have?','files':[]},headers=headers,timeout=10)
                self.assertEqual(reply.status_code,200,reply.text)
                self.assertIn('0 saved numbered clips',reply.json()['chat_reply']['text'])
                wrong=requests.post(base+'chat',json={'project':b['project'],'project_id':a['project_id'],'mode':'director','text':'How many clips do you have?','files':[]},headers=headers,timeout=10)
                self.assertEqual(wrong.status_code,400,wrong.text)
        finally:server.shutdown();server.server_close()

    def test_voice_lookup_does_not_import_from_other_project(self):
        (self.other/'Media'/'foreign.mp4').write_bytes(b'other video')
        with self.assertRaisesRegex(ValueError,'not saved in this project'):
            s.voice_source(self.p,[],'Extract voice from foreign.mp4')
        self.assertFalse((self.p/'Media'/'foreign.mp4').exists())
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
    def test_multi_voice_intent_explicit_filename(self):
        q="Extract voice samples for Dexy and Bayo from the source video Gate_Scene_a1b2c3d4.mp4 without generating any new images."
        self.assertEqual(s.voice_request(q)['aliases'],['Dexy','Bayo'])
        self.assertEqual(s.voice_request("Extract Dexy and Bayo's voices from the source video gate.mp4")['aliases'],['Dexy','Bayo'])
        self.assertEqual(s.voice_request("Can you extract Dexy's voice from the previous clip?")['aliases'],['Dexy'])
        self.assertIsNone(s.voice_request('Generate the next scene using Dexy and Bayo voices'))
        self.assertEqual(s.voice_source(self.p,[],q.replace('Gate_Scene_a1b2c3d4.mp4','gate.mp4')).name,'gate.mp4')
        with self.assertRaises(ValueError):s.voice_source(self.p,[],q)

    def test_multi_voice_analysis_and_real_wav_extraction(self):
        source=self.p/'Media'/'scene.mp4'
        e.ff(['-f','lavfi','-i','color=c=black:s=320x240:r=24:d=7','-f','lavfi','-i','sine=frequency=400:sample_rate=24000:duration=7','-shortest','-c:v','libx264','-c:a','aac',source],30)
        segments=[{'alias':'Dexy','start':0.2,'end':3.2,'reason':'Mocked first line'},{'alias':'Bayo','start':3.5,'end':6.5,'reason':'Mocked second line'}]
        class Reply:
            status_code=200;ok=True
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def json(self):return {'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps({'segments':segments})}]}}]}
        with patch.dict(s.KEYS,{'gemini':'test','argo':'test'}),patch.object(e.requests,'post',return_value=Reply()) as post:
            samples,missing=s.voice_candidates(self.p,source,['Dexy','Bayo'],'Extract voice samples for Dexy and Bayo from scene.mp4','test')
        self.assertEqual(post.call_count,1)
        self.assertEqual(post.call_args.kwargs['json']['contents'][0]['parts'][1]['inlineData']['mimeType'],'video/mp4')
        self.assertFalse(missing)
        self.assertEqual([x['alias'] for x in samples],['Dexy','Bayo'])
        for sample in samples:
            wav=s.target(self.p,sample['name'])
            self.assertAlmostEqual(e.voice_duration(wav),3,places=1)
            self.assertIn(wav.name,s.memory(self.p)[sample['alias']])

    def test_voice_http_dispatch_not_chat_planner(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        base=f'http://127.0.0.1:{server.server_port}'
        fake=[{'name':'dexy.wav','source':'gate.mp4','alias':'Dexy','start':1,'end':4,'reason':'test'},{'name':'bayo.wav','source':'gate.mp4','alias':'Bayo','start':5,'end':8,'reason':'test'}]
        try:
            with patch.object(s,'voice_candidates',return_value=(fake,[])) as extract,patch.object(s,'director_plan',side_effect=AssertionError('voice request reached text planner')):
                reply=requests.post(base+'/studio-api/chat',headers={'X-Dexy-Request':'1'},json={'project':'Film','text':'Extract voice samples for Dexy and Bayo from the source video gate.mp4 without generating any new images.','files':[],'mode':'director'},timeout=3)
            self.assertEqual(reply.status_code,200,reply.text)
            self.assertEqual(reply.json()['references'],['dexy.wav','bayo.wav'])
            self.assertEqual(extract.call_args.args[2],['Dexy','Bayo'])
            self.assertEqual(len(e.read_chat(self.p)[-1]['voice_samples']),2)
        finally:server.shutdown();server.server_close()
    
    def test_uncertain_and_overlapping_segments_not_saved(self):
        segments=[{'alias':'Dexy','start':1,'end':4,'reason':'first'},{'alias':'Bayo','start':2,'end':5,'reason':'second'},{'alias':'Richard','start':None,'end':None,'reason':'uncertain'}]
        def make_wav(source,start,end,out,clean):
            # Real non-silent PCM, so the voice-extraction silence guard is exercised.
            import wave,struct
            with wave.open(str(out),'wb') as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000)
                w.writeframes(struct.pack('<hh',1400,-1400)*36000)
        with patch.object(s,'identify_voice_segments',return_value=(segments,10)),patch.object(e,'extract_voice',side_effect=make_wav) as extract:
            saved,missing=s.voice_candidates(self.p,s.target(self.p,'gate.mp4'),['Dexy','Bayo','Richard'],'extract voices','test')
        self.assertEqual([x['alias'] for x in saved],['Dexy'])
        self.assertEqual([x['alias'] for x in missing],['Bayo','Richard'])
        self.assertEqual(extract.call_count,1)

    def _jasmine_takes(self):
        for take in (1,3):
            name='Clip 23.mp4' if take==1 else 'Clip 23 - Take 3.mp4'
            (self.p/'Media'/name).write_bytes(b'test video '+str(take).encode())
            s.production_record(self.p,{'task_id':'jasmine-take-'+str(take),'clip_number':23,'saved':name,'kind':'generation','prompt':'CLIP 23. JASMINE: "Please call an ambulance now."','submitted_at':take})
        s.set_take_review(self.p,'jasmine-take-3','approved')
        return s.target(self.p,'Clip 23 - Take 3.mp4')

    def test_jasmine_voice_recovery_command_variants(self):
        for phrase in (
            "Automatically recover Jasmine's established voice from the approved Clip 23.",
            "Extract Jasmine's voice from Clip 23. She is the first person to talk.",
            "I told you to extract voice Jasmine's voice from clip 23.",
            "Extract voice from clip 23. Jasmine is the first person to talk.",
            "Use the approved clip 23 and extract Jasmine's voice",
            "Extract Jasmine voice in clip 23",
        ):
            with self.subTest(phrase=phrase):self.assertEqual(s.voice_request(phrase)['aliases'],['Jasmine'])
        self.assertIsNone(s.voice_request('Extract voice from 2 to 7 seconds'))
        self.assertIsNone(s.voice_request('How do I extract a voice from a clip?'))
        h=[{'role':'user','text':"Extract Jasmine's voice from Clip 23"}]
        self.assertEqual(s.voice_followup_aliases("Extract her voice from clip 23 again",h),['Jasmine'])
        self.assertFalse(s.voice_followup_aliases("Extract her voice from clip 22 again",h))

    def test_numbered_voice_source_overrides_unrelated_attachment(self):
        expected=self._jasmine_takes()
        selected=[s.target(self.p,'gate.mp4')]
        self.assertEqual(s.voice_source(self.p,selected,"Extract Jasmine's voice from Clip 23"),expected)
        self.assertEqual(s.voice_source(self.p,selected,"Extract Jasmine's voice from Clip 23 - Take 3"),expected)
        self.assertEqual(s.voice_source(self.p,selected,"Extract Jasmine's voice from Clip 23 - Take 3.mp4"),expected)
        with self.assertRaises(ValueError):s.voice_source(self.p,selected,"Extract Jasmine's voice from Clip 23 - Take 9")
        with self.assertRaises(ValueError):s.voice_source(self.p,selected,"Extract Jasmine's voice from Clip 99")

    def test_voice_recovery_precedes_auto_and_extension_routes(self):
        expected=self._jasmine_takes()
        fake=[{'name':'Jasmine.wav','source':expected.name,'alias':'Jasmine','start':1,'end':4,'reason':'first speaker'}]
        for mode,phrase in (
            ('director',"Extract Jasmine's voice from Clip 23; she is the first speaker. Then generate clips 24 to 29."),
            ('local',"Extract Jasmine's voice from Clip 23. She is the first person to talk."),
            ('director',"Automatically recover Jasmine's established voice from the approved Clip 23."),
        ):
            with self.subTest(mode=mode):
                run={}
                with patch.object(s,'voice_candidates',return_value=(fake,[])) as extract,patch.object(s,'director_auto_plan',side_effect=AssertionError('Voice extraction routed to Auto')),patch.object(s,'director_plan',side_effect=AssertionError('Voice extraction routed to planner')),patch.object(s,'prepare_voice_extension',side_effect=AssertionError('Voice extraction routed to extension')):
                    s.Handler.handle_chat(s.DetachedChat(run),self.p,{'text':phrase,'files':['gate.mp4'],'mode':mode,**({'production_mode':{'action':'video','model':'seedance-2.6'}} if phrase.startswith('Automatically') else {})})
                self.assertEqual(run.get('status'),200)
                self.assertEqual(run['result']['references'],['Jasmine.wav'])
                self.assertEqual(extract.call_args.args[1],expected)
                self.assertEqual(extract.call_args.args[2],['Jasmine'])
                self.assertEqual(extract.call_args.args[3],phrase)

    def test_voice_first_speaker_hint_and_paused_auto_reuse(self):
        expected=self._jasmine_takes()
        e.ff(['-f','lavfi','-i','color=c=black:s=320x240:r=24:d=7','-f','lavfi','-i','sine=frequency=400:sample_rate=24000:duration=7','-shortest','-c:v','libx264','-c:a','aac','-y',expected],30)
        before=expected.read_bytes()
        s.remember(self.p,'Jasmine',['dexy.jpg'])
        s.production_write(self.p,{'id':'paused-voice-test','state':'paused','director_auto':True,'auto_voice':True,'model':'seedance-2.5','references':[],'voice_locks':{},'voice_sources':{'Jasmine':[]},'scenes':[{'number':24,'state':'pending','speakers':['Jasmine'],'speaker_metadata':True}]})
        result=[{'alias':'Jasmine','start':0.2,'end':3.2,'reason':'First speaker clearly audible'}]
        phrase="Extract Jasmine's voice from Clip 23. She is the first person to talk."
        run={}
        with patch.object(s,'identify_voice_segments',return_value=(result,7)) as identify,patch.object(s.e,'submit',side_effect=AssertionError('No paid media submission')):
            s.Handler.handle_chat(s.DetachedChat(run),self.p,{'text':phrase,'files':['gate.mp4'],'mode':'director'})
        self.assertEqual(run['status'],200)
        wav=run['result']['references'][0]
        self.assertEqual(identify.call_args.kwargs['extra_context']['user_voice_cue'],phrase)
        self.assertEqual(expected.read_bytes(),before)
        self.assertAlmostEqual(e.voice_duration(s.target(self.p,wav)),3,places=1)
        self.assertIn('dexy.jpg',s.memory(self.p)['Jasmine'])
        self.assertIn(wav,s.memory(self.p)['Jasmine'])
        job=s.production_read(self.p)
        self.assertEqual(job['state'],'paused')
        self.assertIn(wav,s.director_voice_refs(self.p,job,job['scenes'][0]))
        self.assertFalse(s.director_missing_returning_voices(self.p,job,0))

    def test_silent_extraction_does_not_replace_saved_voice(self):
        import wave
        old=self.p/'Voices'/'old_voice.wav';old.write_bytes(b'old voice')
        s.remember(self.p,'Jasmine',[old.name])
        def silence(source,start,end,out,clean):
            with wave.open(str(out),'wb') as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000)
                w.writeframes(b'\0'*144000)
        with patch.object(s,'identify_voice_segments',return_value=([{'alias':'Jasmine','start':0,'end':3}],10)),patch.object(e,'extract_voice',side_effect=silence):
            samples,missing=s.voice_candidates(self.p,s.target(self.p,'gate.mp4'),['Jasmine'],'Extract Jasmine voice','test')
        self.assertFalse(samples)
        self.assertIn('silent',missing[0]['reason'])
        self.assertEqual(s.memory(self.p)['Jasmine'],[old.name])
        self.assertEqual(list((self.p/'Voices').glob('*.wav')),[old])

    def test_two_video_extension_voice_source_is_never_submitted_as_video(self):
        ext=self.p/'Media'/'housekeeper.mp4';ext.write_bytes(b'extension clip')
        voice=self.p/'Media'/'arrival.mp4';voice.write_bytes(b'voice clip')
        h=[{'role':'user','text':'Extract voice samples for Dexy and Bayo from arrival.mp4','attachments':['housekeeper.mp4','arrival.mp4']}]
        def meta(path):return {'duration':15 if Path(path).name=='housekeeper.mp4' else 30,'audio':True}
        q='Extend only the 15 second clip, other video is for voice reference'
        with patch.object(e,'info',side_effect=meta):
            roles=s.role_selection(self.p,q,[],h)
        self.assertEqual(roles['extension_source'],'housekeeper.mp4')
        self.assertEqual(roles['voice_source'],'arrival.mp4')
        self.assertEqual(roles['aliases'],['Dexy','Bayo'])
        fake=[]
        import wave
        for alias in roles['aliases']:
            name=alias+'.wav'
            with wave.open(str(self.p/'Voices'/name),'wb') as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(b'\x00\x00'*72000)
            s.remember(self.p,alias,[name])
            fake.append({'name':name,'alias':alias,'source':'arrival.mp4','start':0,'end':3})
        prompt='CLIP 19\nDURATION: 30 seconds.\nDEXY: Let us go.\nBAYO: Okay.'
        with patch.object(e,'info',side_effect=meta),patch.object(s,'voice_candidates',return_value=(fake,[])) as extract:
            item=s.prepare_voice_extension(self.p,roles,prompt,h)
        self.assertEqual(extract.call_args.args[1].name,'arrival.mp4')
        plan=item['proposal']
        self.assertEqual(plan['source'],'housekeeper.mp4')
        self.assertEqual(plan['seconds'],30)
        self.assertEqual(plan['references'],['Dexy.wav','Bayo.wav'])
        self.assertNotIn('arrival.mp4',plan['references'])
        self.assertIn(item['approval'],s.PENDING)
        self.assertFalse(s.ACTIVE)

    def test_two_video_extension_ambiguous_duration_does_not_guess(self):
        a=self.p/'Media'/'a.mp4';a.write_bytes(b'a')
        b=self.p/'Media'/'b.mp4';b.write_bytes(b'b')
        with patch.object(e,'info',return_value={'duration':15,'audio':True}):
            with self.assertRaises(ValueError):s.role_selection(self.p,'Extend only the 15 second clip, other video is for voice reference',[a,b],[])

    def test_many_video_roles_ignore_unselected_video(self):
        names=['one.mp4','two.mp4','three.mp4','four.mp4']
        vids=[]
        for n in names:
            v=self.p/'Media'/n;v.write_bytes(b'fake');vids.append(v)
        with patch.object(e,'info',return_value={'duration':20,'audio':True}):
            roles=s.role_selection(self.p,'Extend the third video',vids,[])
            self.assertEqual(roles['extension_source'],'three.mp4')
            self.assertEqual(roles['voice_sources'],[])
            item=s.prepare_voice_extension(self.p,roles,'CLIP 4\nDURATION: 15 seconds.\nHe walks away.',[])
            self.assertEqual(item['proposal']['source'],'three.mp4')
            self.assertEqual(item['proposal']['references'],[])
            self.assertEqual(item['proposal']['seconds'],15)
            self.assertIn(item['approval'],s.PENDING)
        self.assertFalse(s.ACTIVE)

    def test_separate_attachment_batches_recovered(self):
        ext=self.p/'Media'/'scene.mp4';ext.write_bytes(b'x')
        voice=self.p/'Media'/'speech.mp4';voice.write_bytes(b'x')
        h=[{'role':'user','text':'Attached reference media.','attachments':[ext.name]},
           {'role':'assistant','text':'Saved'},
           {'role':'user','text':'Attached reference media.','attachments':[voice.name]},
           {'role':'assistant','text':'Saved'}]
        with patch.object(e,'info',side_effect=lambda p:{'duration':15 if p==ext else 30,'audio':True}):
            roles=s.role_selection(self.p,'Extend only the 15 second clip, other video is for voice reference',[],h)
        self.assertEqual(roles['extension_source'],ext.name)
        self.assertEqual(roles['voice_sources'],[voice.name])

    def test_explicit_audio_sources_and_saved_images(self):
        names=['first.mp4','second.mp4','third.mp4','ignored.mp4']
        for n in names:(self.p/'Media'/n).write_bytes(b'x')
        roles=s.role_selection(self.p,'CLIP 5\nDEXY: Hello.\nBAYO: Hi.',[s.target(self.p,'dexy.jpg')],[],
            {'extension_source':names[0],'voice_sources':names[1:3]})
        import wave
        def fake_extract(p,source,aliases,*args):
            alias='Dexy' if source.name==names[1] else 'Bayo'
            n=alias+'.wav'
            with wave.open(str(self.p/'Voices'/n),'wb') as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(b'\x00\x00'*72000)
            return ([{'name':n,'alias':alias,'source':source.name,'start':0,'end':3}], [{'alias':a,'reason':'Not found'} for a in aliases if a!=alias])
        with patch.object(e,'info',return_value={'duration':15,'audio':True}),patch.object(s,'voice_candidates',side_effect=fake_extract) as extract:
            item=s.prepare_voice_extension(self.p,roles,'CLIP 5\nDURATION: 15 seconds.\nDEXY: Hello.\nBAYO: Hi.',[])
        self.assertEqual([x.args[1].name for x in extract.call_args_list],names[1:3])
        self.assertEqual(item['proposal']['source'],names[0])
        self.assertEqual(set(item['proposal']['references']),{'dexy.jpg','Dexy.wav','Bayo.wav'})
        self.assertIn(item['approval'],s.PENDING)

    def test_older_chat_missing_pair_recovers_as_picker_not_400(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        base=f'http://127.0.0.1:{server.server_port}'
        e.save_chat(self.p,[{'role':'user','text':'Extend only the 15 second clip, other video is for voice reference','attachments':[]},{'role':'assistant','text':'Send the script.'}])
        prompt='CLIP 19\nDURATION: 15 seconds.\nDEXY: Let us go.\nBAYO: Okay.'
        try:
            with patch.object(s,'director_plan',side_effect=AssertionError('role request reached planner')):
                reply=requests.post(base+'/studio-api/chat',headers={'X-Dexy-Request':'1'},json={'project':'Film','text':prompt,'files':[],'mode':'director'},timeout=3)
            self.assertEqual(reply.status_code,200,reply.text)
            item=e.read_chat(self.p)[-1]
            self.assertTrue(item['voice_extension']['awaiting_selection'])
            self.assertEqual(item['voice_extension']['scene_prompt'],prompt)
            self.assertTrue(reply.json()['keep_references'])
            self.assertFalse(s.PENDING)
            # Select an already-saved video without reattaching it or uploading.
            with patch.object(e,'info',return_value={'duration':15,'audio':True}):
                reply=requests.post(base+'/studio-api/chat',headers={'X-Dexy-Request':'1'},json={'project':'Film','text':prompt,'files':[],'mode':'director','reference_roles':{'extension_source':'gate.mp4','voice_sources':[]}},timeout=3)
            self.assertEqual(reply.status_code,200,reply.text)
            item=e.read_chat(self.p)[-1]
            self.assertEqual(item['proposal']['source'],'gate.mp4')
            self.assertEqual(item['proposal']['references'],[])
            self.assertIn(item['approval'],s.PENDING)
        finally:server.shutdown();server.server_close()
    
    def test_roles_persist_across_follow_up_and_preserve_sources(self):
        for n in ['extend.mp4','unused.mp4','third.mp4']:(self.p/'Media'/n).write_bytes(b'x')
        roles=s.role_selection(self.p,'Extend the first video',[s.target(self.p,n) for n in ['extend.mp4','unused.mp4','third.mp4']],[])
        h=[{'role':'assistant','text':'Selected','voice_extension':roles},{'role':'user','text':'Attached media.','attachments':[]},{'role':'assistant','text':'Saved'}]
        self.assertEqual(s.pending_voice_roles(h),roles)
        self.assertIsNone(s.pending_voice_roles(h+[{'role':'assistant','text':'Review','proposal':{ 'action':'extend'}}]))
    
    def test_auto_saved_video_duration_with_empty_attachment_history(self):
        for name in ['chosen_scene.mp4','another_scene.mp4','third_scene.mp4']:(self.p/'Media'/name).write_bytes(b'test video')
        def meta(path):return {'duration':15 if Path(path).name=='chosen_scene.mp4' else 30,'audio':True}
        with patch.object(e,'info',side_effect=meta):
            roles=s.role_selection(self.p,'Extend the 15 sec clip',[],[])
        self.assertEqual(roles['extension_source'],'chosen_scene.mp4')
        self.assertEqual(roles['voice_sources'],[])
        self.assertEqual(s.PENDING,{})

    def test_duration_and_human_source_title_resolve_ties(self):
        for name in ['room_scene_1234abcd.mp4','gatekeeper_chases_visitor_a1b2c3d4.mp4','arrival_5678abcd.mp4']:(self.p/'Media'/name).write_bytes(b'fake')
        prompt="CLIP 4\nDURATION: 30 seconds.\nContinue seamlessly from the final frame of the gatekeeper's clip."
        with patch.object(e,'info',return_value={'duration':15,'audio':True}):
            roles=s.role_selection(self.p,'Extend the 15 sec clip',[],[],scene_text=prompt)
            self.assertEqual(roles['extension_source'],'gatekeeper_chases_visitor_a1b2c3d4.mp4')
            # Identically long unrelated saved videos must not silently win.
            with self.assertRaises(ValueError):s.role_selection(self.p,'Extend the 15 sec clip',[],[])

    def test_followup_uses_saved_prompt_and_explicit_voice_source_without_selector(self):
        source=self.p/'Media'/'scene_ending.mp4';source.write_bytes(b'fake')
        voice=self.p/'Media'/'conversation.mp4';voice.write_bytes(b'fake')
        (self.p/'Media'/'unrelated.mp4').write_bytes(b'fake')
        history=[{'role':'user','text':'Extract voice samples for Alex and Ben from conversation.mp4','attachments':[]},
            {'role':'assistant','text':'Ready.'},{'role':'user','text':'Extend only the 15 second clip, other video is for voice reference','attachments':[]},
            {'role':'assistant','text':'Send the script.'}]
        prompt='CLIP 4\nDURATION: 15 seconds.\nALEX: Let us go.\nBEN: Okay.\nACTING AND CAMERA: Natural.\nSTRICT CONTINUITY: Same clothes.'
        history.extend([{'role':'user','text':prompt,'attachments':[]},
            {'role':'assistant','text':'Choose a saved video.','voice_extension':{'awaiting_selection':True,'scene_prompt':prompt,'candidate_videos':[],'references':[]}}])
        e.save_chat(self.p,history)
        import wave
        def fake_extract(p,source,aliases,*args):
            self.assertEqual(source.name,'conversation.mp4')
            self.assertEqual(aliases,['Alex','Ben'])
            samples=[]
            for alias in aliases:
                n=alias+'.wav'
                with wave.open(str(self.p/'Voices'/n),'wb') as w:
                    w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(b'\x00\x00'*72000)
                samples.append({'name':n,'alias':alias,'source':source.name,'start':0,'end':3})
            return samples,[]
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        base=f'http://127.0.0.1:{server.server_port}'
        try:
            with patch.object(e,'info',side_effect=lambda path:{'duration':15 if Path(path).name=='scene_ending.mp4' else 30,'audio':True}),patch.object(s,'voice_candidates',side_effect=fake_extract) as extract,patch.object(s,'director_plan',side_effect=AssertionError('unexpected planner')):
                reply=requests.post(base+'/studio-api/chat',headers={'X-Dexy-Request':'1'},json={'project':'Film','text':'Extend the 15 sec clip','files':[],'mode':'director'},timeout=5)
            self.assertEqual(reply.status_code,200,reply.text)
            item=e.read_chat(self.p)[-1]
            self.assertEqual(extract.call_count,1)
            self.assertEqual(item['proposal']['source'],source.name)
            self.assertEqual(item['proposal']['prompt'],prompt)
            self.assertEqual(item['proposal']['references'],['Alex.wav','Ben.wav'])
            self.assertEqual(item['proposal']['seconds'],15)
            self.assertIn(item['approval'],s.PENDING)
            self.assertFalse(s.ACTIVE)
        finally:server.shutdown();server.server_close()

    def test_automatic_source_number_prior_registered_take(self):
        for name in ['previous_take.mp4','other_take.mp4']:(self.p/'Media'/name).write_bytes(b'fake')
        jobs={'job1':{'saved':'previous_take.mp4','clip_number':3,'review_status':'approved'},'job2':{'saved':'other_take.mp4','clip_number':2,'review_status':'approved'}}
        with patch.object(e,'info',return_value={'duration':15,'audio':True}),patch.object(s,'clip_jobs',return_value=jobs):
            roles=s.role_selection(self.p,'Extend the 15 second clip',[],[],scene_text='CLIP 4\nDURATION: 30 seconds.\nThe next scene begins.')
        self.assertEqual(roles['extension_source'],'previous_take.mp4')

    def test_scene_headers_are_not_voice_characters(self):
        prompt='DURATION: 30 seconds.\nALEX: Hi.\nBEN: Hello.\nACTING AND CAMERA: Natural.\nSTRICT CONTINUITY: Same costume.'
        self.assertEqual(s.character_labels(prompt,[]),['Alex','Ben'])

    def test_explicit_visual_and_voice_roles_provider_payload_and_cost(self):
        import wave
        names=['source.mp4','visual_a.mp4','visual_b.mp4','speech.mp4','unselected.mp4']
        for n in names:(self.p/'Media'/n).write_bytes(b'fake')
        source,va,vb,speech,unused=[s.target(self.p,n) for n in names]
        durations={source.name:10,va.name:7,vb.name:8,speech.name:25,unused.name:27}
        def meta(path):return {'duration':durations[Path(path).name],'audio':True}
        voice=self.p/'Voices'/'Alex.wav'
        with wave.open(str(voice),'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(b'\x00\x00'*72000)
        sample={'name':voice.name,'alias':'Alex','source':speech.name,'start':0,'end':3}
        prompt='CLIP 4\nDURATION: 15 seconds.\nALEX: Let us go.'
        selection={'extension_source':source.name,'voice_sources':[speech.name],'visual_sources':[va.name,vb.name]}
        with patch.object(e,'info',side_effect=meta),patch.object(s,'voice_candidates',return_value=([sample],[])) as extract:
            roles=s.role_selection(self.p,prompt,[source,va,vb,speech,unused,s.target(self.p,'dexy.jpg')],[],selection,{'context':10,'seconds':15})
            item=s.prepare_voice_extension(self.p,roles,prompt,[])
            plan=item['proposal']
            self.assertEqual(extract.call_args.args[1],speech)
            self.assertEqual(plan['source'],source.name)
            self.assertEqual(plan['visual_sources'],[va.name,vb.name])
            self.assertEqual(set(plan['references']),{va.name,vb.name,voice.name,'dexy.jpg'})
            self.assertEqual(plan['reference_video_seconds'],25)
            self.assertAlmostEqual(plan['estimate'],40*e.EXT_RATES['480p'],places=4)
            self.assertEqual([x['name'] for x in plan['mapping'] if x['kind']=='video'],[source.name,va.name,vb.name])
            rechecked=s.edited_proposal(self.p,plan,{'prompt':prompt})
            self.assertEqual(rechecked['visual_sources'],[va.name,vb.name])
            snapshot=s.production_snapshot(plan,plan['references'],prompt)
            self.assertEqual(snapshot['visual_sources'],[va.name,vb.name])
            receipt={}
            with patch.object(e,'argo_video_upload',side_effect=lambda v,k:{'url':'https://example.test/'+Path(v).name}) as upload,patch.object(e,'argo_upload',return_value={'url':'https://example.test/still'}),patch.object(e,'argo_audio_upload',return_value={'url':'https://example.test/voice'}) as audio,patch.object(e,'api',return_value={'request_id':'job1'}) as api:
                e.submit_extension('fake',source,prompt,15,'480p',context_seconds=10,refs=[s.target(self.p,'dexy.jpg')],audio_refs=[voice],receipt=receipt,video_refs=[va,vb])
                self.assertEqual([c.args[0] for c in upload.call_args_list],[source,va,vb])
                self.assertEqual(audio.call_args.args[0],voice)
                body=api.call_args.args[3]
                self.assertEqual(body['omni_reference_task_type'],'extend')
                self.assertEqual([x['url'] for x in body['reference_videos']],['https://example.test/'+n for n in names[:3]])
                self.assertEqual(receipt['source_video_seconds'],[10,7,8])
                self.assertEqual(receipt['video_count'],3)
                self.assertEqual(receipt['audio_count'],1)
            with self.assertRaisesRegex(ValueError,'distinct'):
                s.role_selection(self.p,prompt,[source,va],[],{'extension_source':source.name,'voice_sources':[va.name],'visual_sources':[va.name]})
            with self.assertRaisesRegex(ValueError,'30 seconds or less'):
                e.extension_visual_durations(source,20,[va,vb])
            with self.assertRaisesRegex(ValueError,'additional video'):
                s.clean_director(self.p,dict(plan,visual_sources=[]),[],prompt)
        self.assertFalse(s.ACTIVE)

    def test_voice_only_correction_same_duration_as_extension(self):
        source=self.p/'Media'/'scene_ending.mp4';source.write_bytes(b'fake')
        voice=self.p/'Media'/'earlier_arrival.mp4';voice.write_bytes(b'fake')
        prompt='CLIP 4\nDURATION: 15 seconds.\nALEX: Let us go.'
        e.save_chat(self.p,[{'role':'user','text':'Extend the 15 sec clip','attachments':[source.name]},{'role':'assistant','text':'Send the script.'},{'role':'user','text':prompt,'attachments':[]},{'role':'assistant','text':'Choose a saved video.','voice_extension':{'awaiting_selection':True,'scene_prompt':prompt,'role_request':'Extend the 15 sec clip','candidate_videos':[source.name,voice.name]}}])
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            def meta(path):return {'duration':15 if Path(path).name in (source.name,voice.name) else 30,'audio':True}
            import wave
            out=self.p/'Voices'/'Alex.wav'
            with wave.open(str(out),'wb') as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(b'\x00\x00'*72000)
            sample={'name':out.name,'alias':'Alex','source':voice.name,'start':0,'end':3}
            with patch.object(e,'info',side_effect=meta),patch.object(s,'voice_candidates',return_value=([sample],[])) as extract,patch.object(s,'director_plan',side_effect=AssertionError('unexpected planner')):
                reply=requests.post(f'http://127.0.0.1:{server.server_port}/studio-api/chat',headers={'X-Dexy-Request':'1'},json={'project':'Film','text':'Earlier arrival file is the source for voice','files':[voice.name],'mode':'director'},timeout=5)
            self.assertEqual(reply.status_code,200,reply.text)
            item=e.read_chat(self.p)[-1]
            self.assertEqual(item['proposal']['source'],source.name)
            self.assertEqual(item['proposal']['prompt'],prompt)
            self.assertEqual(item['proposal']['references'],[out.name])
            self.assertEqual(extract.call_args.args[1],voice)
            self.assertIn(item['approval'],s.PENDING)
        finally:server.shutdown();server.server_close()

    def test_numbered_auto_save_is_idempotent_and_preserves_retakes(self):
        rows=[
            {'task_id':'clip18','kind':'generation','prompt':'CLIP 18\nA scene.'},
            {'task_id':'clip19','kind':'extension','source':'gate.mp4','clip_number':19,'prompt':'CLIP 19\nContinue.'},
            {'task_id':'retake19','kind':'extension','source':'gate.mp4','clip_number':19,'retake_of':'clip19','prompt':'A revised scene.'},
            {'task_id':'unknown','kind':'generation','prompt':'A scene without a clip heading.'},
            {'task_id':'clip20','kind':'generation','prompt':'CLIP 20\nA scene.'},
        ]
        for row in rows:
            journal=self.p/('extensions.jsonl' if row['kind']=='extension' else 'jobs.jsonl')
            with journal.open('a') as f:f.write(json.dumps(row)+'\n')
        # A pre-existing video (e.g. imported) must never be replaced.
        old=self.p/'Media'/'Clip 20.mp4';old.write_bytes(b'original')
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        base=f'http://127.0.0.1:{server.server_port}/studio-api/'
        def post(path,**data):
            return requests.post(base+path,headers={'X-Dexy-Request':'1'},json={'project':'Film',**data},timeout=5)
        def download(key,tid,path):
            path.write_bytes(tid.encode());return path
        try:
            with patch.object(e,'status',return_value={'status':'done'}),patch.object(e,'download',side_effect=download) as get:
                for task,expected in [('clip18','Clip 18.mp4'),('clip19','Clip 19.mp4'),('retake19','Clip 19 - Take 2.mp4'),('clip20','Clip 20 - Take 2.mp4')]:
                    reply=post('save',task=task)
                    self.assertEqual(reply.status_code,200,reply.text)
                    self.assertEqual(reply.json()['name'],expected)
                    self.assertEqual((self.p/'Media'/expected).read_bytes(),task.encode())
                    self.assertEqual(post('save',task=task).json()['name'],expected)
                self.assertEqual(get.call_count,4)
                self.assertEqual(old.read_bytes(),b'original')
                self.assertTrue(post('save',task='unknown').json()['name'].startswith('generated_unknown_'))
                jobs=s.clip_jobs(self.p)
                self.assertEqual(jobs['clip18']['clip_number'],18)
                self.assertEqual(jobs['retake19']['saved'],'Clip 19 - Take 2.mp4')
                assets={f['name']:f['kind'] for f in s.files(self.p)}
                self.assertEqual(assets['Clip 18.mp4'],'Generated videos')
                self.assertEqual(assets['Clip 19.mp4'],'Extensions')
                self.assertEqual(assets['Clip 20.mp4'],'Imported / other videos')
                self.assertEqual(post('delete',file='Clip 19.mp4',confirm=True).status_code,200)
                self.assertEqual(post('save',task='clip19').status_code,400)
                self.assertEqual(get.call_count,5)
                self.assertEqual((self.p/'Media'/'Clip 19 - Take 2.mp4').read_bytes(),b'retake19')
        finally:server.shutdown();server.server_close()

    def test_numbered_save_recovers_reservation_and_existing_legacy_file(self):
        row={'task_id':'newtask','kind':'generation','clip_number':19}
        journal=self.p/'jobs.jsonl'
        journal.write_text(json.dumps(row)+'\n')
        dest=s.reserve_numbered_output(self.p,'newtask',row,19)
        self.assertEqual(dest.name,'Clip 19.mp4')
        saved=s.records(self.p)['newtask']
        self.assertEqual(saved['save_target'],dest.name)
        self.assertEqual(s.reserve_numbered_output(self.p,'newtask',saved,19),dest)
        self.assertIsNone(s.saved_clip(self.p,'newtask',saved))
        # Simulate crash after atomic download but before saved journal entry.
        dest.write_bytes(b'already downloaded')
        self.assertEqual(s.saved_clip(self.p,'newtask',saved),dest.name)
        self.assertEqual(s.clip_jobs(self.p)['newtask']['saved'],dest.name)
        legacy=self.p/'Media'/'generated_legacy_abcdef12.mp4';legacy.write_bytes(b'old')
        old={'task_id':'legacy','kind':'generation','clip_number':18}
        with journal.open('a') as f:f.write(json.dumps(old)+'\n')
        self.assertEqual(s.saved_clip(self.p,'legacy',old),legacy.name)
        self.assertTrue(legacy.exists())

    def test_project_script_recall_survives_long_history_and_single_scene_updates(self):
        older='CLIP 18\nDURATION: 15 seconds.\nALEX: I am leaving now.\nBAYO: Please stay with me.\nACTION: They stand at a gate.'
        next_scene='CLIP 19\nDURATION: 15 seconds.\nALEX: I will return tomorrow.\nACTION: Alex puts on his glasses and walks away.'
        history=[{'role':'user','text':older+'\n\n'+next_scene}]
        history.extend({'role':'user' if i%2==0 else 'assistant','text':'Routine conversation '+str(i)} for i in range(40))
        history.append({'role':'user','text':'CLIP 20\nDURATION: 15 seconds.\nACTION: '+('Scene detail. '*450)})
        history.append({'role':'assistant','text':'CLIP 19\nDURATION: 15 seconds.\nALEX: Incorrect draft.\nACTION: Alex stays by the gate.'})
        history.append({'role':'user','text':'Clip 19 prompt again'})
        index=s.project_script_index(history)['clips']
        self.assertEqual(index[18]['text'],older)
        self.assertEqual(index[19]['text'],next_scene)
        self.assertIn(20,index)
        self.assertTrue(any(older in x['text'] for x in s.director_history(history,'next clip',True)))
        ctx=s.script_context(history,'next clip',{'job':{'clip_number':18,'saved':'Clip 18.mp4'}})
        self.assertEqual(ctx['known_clip_numbers'],[18,19,20])
        self.assertEqual(ctx['saved_clip_numbers'],[18])
        self.assertEqual(next(x for x in ctx['sections'] if x['number']==19)['text'],next_scene)
        revised='CLIP 19\nDURATION: 15 seconds.\nALEX: I am going home.\nACTION: Alex puts on sunglasses and walks away.'
        history.append({'role':'user','text':revised})
        self.assertEqual(s.exact_script_recall('Drop clip 19 prompt again',history)['text'],revised)
        self.assertEqual(s.project_script_index(history)['clips'][18]['text'],older)
        self.assertIsNone(s.exact_script_recall('Generate clip 19',history))
        self.assertIn('do not have',s.exact_script_recall('Give me clip 25 script',history)['text'])

    def test_director_exact_script_recall_is_local_and_no_generation(self):
        scene='CLIP 19\nDURATION: 15 seconds.\nALEX: Here is the original dialogue.\nACTION: Alex leaves with Sam.'
        e.save_chat(self.p,[{'role':'user','text':scene}]+[{'role':'assistant','text':'Other conversation '+str(i)} for i in range(25)])
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with patch.object(s,'director_plan',side_effect=AssertionError('unexpected model call')):
                reply=requests.post(f'http://127.0.0.1:{server.server_port}/studio-api/chat',headers={'X-Dexy-Request':'1'},json={'project':'Film','text':'Drop clip 19 prompt again','files':[],'mode':'director'},timeout=5)
            self.assertEqual(reply.status_code,200,reply.text)
            self.assertEqual(reply.json()['chat_reply']['text'],scene)
            self.assertEqual(e.read_chat(self.p)[-1]['script_recalled'],19)
            self.assertFalse(s.PENDING)
            self.assertFalse(s.ACTIVE)
        finally:server.shutdown();server.server_close()

    def test_saved_numbered_scene_used_with_extension_roles(self):
        scene='CLIP 19\nDURATION: 15 seconds.\nALEX: Original dialogue retained.\nACTION: Alex puts on his glasses and leaves.'
        e.save_chat(self.p,[{'role':'user','text':scene}]+[{'role':'assistant','text':'Other conversation '+str(i)} for i in range(20)])
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with patch.object(e,'info',return_value={'duration':15,'audio':True}),patch.object(s,'director_plan',side_effect=AssertionError('unexpected model call')):
                reply=requests.post(f'http://127.0.0.1:{server.server_port}/studio-api/chat',headers={'X-Dexy-Request':'1'},json={'project':'Film','text':'Clip 19','files':['gate.mp4'],'mode':'director','production_mode':{'action':'extend','seconds':15,'context':10,'resolution':'480p','direction':'forward'},'reference_roles':{'extension_source':'gate.mp4','voice_sources':[],'visual_sources':[]}},timeout=5)
            self.assertEqual(reply.status_code,200,reply.text)
            item=e.read_chat(self.p)[-1]
            self.assertEqual(item['proposal']['prompt'],scene)
            self.assertEqual(item['proposal']['clip_number'],19)
            self.assertEqual(item['proposal']['source'],'gate.mp4')
            self.assertFalse(s.ACTIVE)
        finally:server.shutdown();server.server_close()

    def test_role_extension_performance_pass_preserves_script_and_inputs(self):
        scene='CLIP 7\nDURATION: 15 seconds.\nALEX: Did you see that?\nMORGAN: Yes.\nAlex turns and leaves.'
        roles={'extension_source':'gate.mp4','voice_sources':[],'visual_sources':[],'references':['dexy.jpg'],'settings':{'seconds':15,'context':10,'direction':'forward','resolution':'480p'}}
        notes='Alex turns his attention toward Morgan before speaking. Morgan meets Alex’s gaze and reacts after the question, then answers; Alex turns away only after that reply.'
        with patch.dict(s.KEYS,{'argo':'test'}),patch.object(e,'info',return_value={'duration':15,'audio':True}),patch.object(e,'frame',return_value=14.9) as frame,patch.object(e,'image_data',return_value='data:image/jpeg;base64,FAKE'),patch.object(s,'director_request',return_value=json.dumps({'message':'Acting notes prepared','direction':notes})) as request,patch.object(e,'submit_extension',side_effect=AssertionError('No paid video generation before approval')):
            item=s.prepare_voice_extension(self.p,roles,scene,[])
            plan=item['proposal']
            self.assertTrue(plan['prompt'].startswith(scene+'\n\nPERFORMANCE AND BLOCKING'))
            self.assertIn(notes,plan['prompt'])
            self.assertEqual(plan['source'],'gate.mp4')
            self.assertEqual(plan['references'],['dexy.jpg'])
            self.assertEqual(plan['seconds'],15)
            self.assertEqual(plan['context'],10)
            self.assertEqual(plan['clip_number'],7)
            self.assertEqual(request.call_count,1)
            self.assertEqual(frame.call_count,1)
            self.assertEqual(frame.call_args.args[0],s.target(self.p,'gate.mp4'))
            self.assertEqual(frame.call_args.args[1],15)
            self.assertIn('intended listener',request.call_args.args[0]['messages'][0]['content'])
            self.assertIn('continue from its ending',plan['submitted_prompt'])
            self.assertTrue(item.get('approval'))
            self.assertFalse(s.ACTIVE)
            # Approval receives exactly the editable refined prompt, without another planning call.
            checked=s.edited_proposal(self.p,plan,{'prompt':plan['prompt']})
            self.assertEqual(checked['prompt'],plan['prompt'])
            self.assertEqual(s.proposal_prompt(checked),plan['submitted_prompt'])
            self.assertEqual(request.call_count,1)
            reused=s.prepare_voice_extension(self.p,roles,scene,[item])
            self.assertEqual(reused['proposal']['prompt'],plan['prompt'])
            self.assertIn('no new planning request',reused['text'])
            self.assertEqual(request.call_count,1)
            self.assertEqual(frame.call_count,1)
            revised=s.prepare_voice_extension(self.p,roles,scene+'\nAlex also looks at Morgan before leaving.',[item])
            self.assertEqual(request.call_count,2)
            self.assertNotEqual(revised['proposal']['acting_pass_key'],plan['acting_pass_key'])

    def test_performance_pass_fallback_and_exact_prompt_opt_out(self):
        scene='CLIP 3\nDURATION: 15 seconds.\nALEX: Hello.'
        roles={'extension_source':'gate.mp4','voice_sources':[],'visual_sources':[],'references':[],'settings':{'seconds':15,'context':10,'direction':'backward','resolution':'480p'}}
        with patch.dict(s.KEYS,{'argo':'test'}),patch.object(e,'info',return_value={'duration':15,'audio':True}),patch.object(e,'frame',side_effect=ValueError('No boundary frame')) as frame,patch.object(s,'director_request',side_effect=RuntimeError('test model unavailable')) as request:
            item=s.prepare_voice_extension(self.p,roles,scene,[])
            self.assertIn('basic natural-performance',item['text'].lower())
            self.assertTrue(item['proposal']['prompt'].startswith(scene))
            self.assertIn('Lead into the opening image',item['proposal']['prompt'])
            self.assertIn('new footage ends at its opening',item['proposal']['submitted_prompt'])
            self.assertEqual(frame.call_args.args[1],0)
            self.assertEqual(request.call_count,1)
            exact=scene+'\nUse my prompt exactly.'
            item=s.prepare_voice_extension(self.p,roles,exact,[])
            self.assertEqual(item['proposal']['prompt'],exact)
            self.assertEqual(request.call_count,1)
            # Normal director already refined the prompt; do not make a second model call.
            item=s.prepare_voice_extension(self.p,roles,scene,[],refine=False)
            self.assertEqual(item['proposal']['prompt'],scene)
            self.assertEqual(request.call_count,1)

    def test_normal_director_receives_performance_rules(self):
        with patch.object(s,'director_request',return_value='{"message":"Ready","action":"chat","references":[]}') as request:
            s.director_plan(self.p,'Please plan a dialogue scene',[],[])
            rules=request.call_args.args[0]['messages'][0]['content']
            self.assertIn('reaction cannot precede what triggers it',rules)
            self.assertIn('assigned character mouths that line',rules)
            self.assertIn('character-specific staging',rules)

    def test_independent_catalog_available_even_when_selected_chat_is_unreadable(self):
        chat=self.p/'studio_chat.json'
        chat.write_text('broken test JSON')
        original=chat.read_bytes()
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            base=f'http://127.0.0.1:{server.server_port}/studio-api/'
            self.assertEqual(requests.get(base+'state?project=Film',timeout=5).status_code,400)
            catalog=requests.get(base+'catalog',timeout=5)
            self.assertEqual(catalog.status_code,200)
            self.assertIn('Film',catalog.json()['projects'])
            film=next(p for p in catalog.json()['spaces'] if p['name']=='Film')
            self.assertEqual(film['count'],2)
            library=requests.get(base+'library',timeout=5).json()
            self.assertTrue(any(f['project']=='Film' and f['name']=='gate.mp4' for f in library['files']))
            self.assertEqual(chat.read_bytes(),original)
        finally:server.shutdown();server.server_close()

if __name__=='__main__':unittest.main()
