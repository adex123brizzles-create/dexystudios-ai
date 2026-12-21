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
        self.payload=dict(text=SCRIPT,source='source.mp4',references=['actor.png'],model='seedance-2.5',resolution='720p',seconds=30,context=20,ratio='16:9',assemble=True,clip_modes={'7':'extend','8':'extend','9':'extend'})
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
        self.assertTrue(all('MASTER REFERENCE PRIORITY' in x[2] and 'identity drift or voice drift' in x[2] for x in self.calls))
        self.assertTrue(all('FINAL ASSEMBLY' not in x[2] for x in self.calls))
        self.assertEqual([r['file'] for r in job['scenes']],['Clip 7.mp4','Clip 8.mp4','Clip 9.mp4'])
        self.assertTrue((self.p/'Media'/'assembled.mp4').is_file())
        self.assertAlmostEqual(job['spent_estimate'],job['estimated_cap'])
    def test_provider_native_extension_payload_contains_source_images_and_audio(self):
        source=self.p/'Media'/'source.mp4';image=self.p/'Media'/'actor.png';voice=self.p/'Voices'/'voice.wav'
        voice.write_bytes(b'fake WAV')
        receipt={}
        with patch.object(s.e,'voice_duration',return_value=3),patch.object(s.e,'argo_video_upload',return_value={'url':'https://example.test/clip.mp4'}),patch.object(s.e,'argo_upload',return_value={'url':'https://example.test/master.png'}),patch.object(s.e,'argo_audio_upload',return_value={'url':'https://example.test/master.wav'}),patch.object(s.e,'api',return_value={'request_id':'offline-extension'}) as api:
            tid=s.e.submit_extension('offline',source,'Preserve master identity and voice.',30,'480p',context_seconds=30,refs=[image],audio_refs=[voice],receipt=receipt)
        self.assertEqual(tid,'offline-extension')
        body=api.call_args.args[3]
        self.assertEqual(body['omni_reference_task_type'],'extend')
        self.assertEqual(body['reference_videos'],[{'url':'https://example.test/clip.mp4'}])
        self.assertEqual(body['reference_images'],[{'url':'https://example.test/master.png'}])
        self.assertEqual(body['reference_audios'],[{'url':'https://example.test/master.wav'}])
        self.assertEqual([receipt[k] for k in ('video_count','image_count','audio_count')],[1,1,1])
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
    def test_scene_direction_partitions_extension_and_fresh(self):
        text='''CLIP 1 [NEW] — house
A character in a home talks to a friend and looks towards the open door.
CLIP 2 [EXTEND] — house
Continue the exact previous shot, the character walks towards the door.
CLIP 3 [NEW] — park
Cut to a different location, a park. A character sits on the bench thinking.
CLIP 4 — park
An unrelated fresh establishing shot of the park and the trees beyond.'''
        payload=dict(self.payload,text=text,source=None,clip_modes={},assemble=True)
        job=s.production_prepare(self.p,payload)
        self.assertEqual([r['render_mode'] for r in job['scenes']],['new','extend','new','new'])
        self.assertAlmostEqual(job['estimated_cap'],3*30*s.e.MODELS['seedance-2.5']['720p']+s.e.extension_estimate(20,30,'720p')[1])
        job.update(id='test-sequence',state='queued',created=1,assembly_file='assembled.mp4',pause_requested=False);s.production_write(self.p,job)
        calls=[]
        def fresh(*a,**kw):
            calls.append(('new',a[2]));return 'fresh-'+str(len(calls))
        def extend(*a,**kw):
            calls.append(('extend',a[1].name));return 'extend-'+str(len(calls))
        with patch.object(s.e,'submit',side_effect=fresh):
            result=self.execute(submit=extend)
        self.assertEqual(result['state'],'done',result.get('error'))
        self.assertEqual([x[0] for x in calls],['new','extend','new','new'])
        self.assertEqual(calls[1][1],'Clip 1.mp4')
        self.assertTrue(all(not r.get('source') for r in (result['scenes'][0],result['scenes'][2],result['scenes'][3])))
    def test_catalogue(self):
        s.remember(self.p,'Actor',['actor.png']);self.assertEqual(s.production_catalog(self.p),{'Actor':['actor.png']})
class IndependentBatchTests(unittest.TestCase):
    def setUp(self):
        self.p=s.project(self.id().split('.')[-1][:65],create=True)
        for name in ['perfume.png','shoe.png','watch.png','headphones.png','other.mp4']:
            (self.p/'Media'/name).write_bytes(b'test')
        key=patch.dict(s.KEYS,{'argo':'offline-test-key'});key.start();self.addCleanup(key.stop)
        self.payload=dict(mode='independent',request_id='batch-test-1234567890',model='seedance-2.0-mini',resolution='720p',seconds=10,ratio='16:9',budget=3,clips=[
            {'prompt':'Luxury perfume advertisement','references':['perfume.png']},
            {'prompt':'Sports sneaker advertisement','references':['shoe.png']},
            {'prompt':'Luxury wristwatch advertisement','references':['watch.png'],'model':'wan-3','seconds':8,'resolution':'720p'},
            {'prompt':'Wireless headphones advertisement','references':['headphones.png']}])
    def test_isolated_prompts_settings_and_media_no_join(self):
        job=s.production_prepare(self.p,self.payload)
        self.assertFalse(job['assemble']);self.assertAlmostEqual(job['estimated_cap'],3*.643+8*.058)
        self.assertTrue(all(r['source'] is None for r in job['scenes']))
        job.update(id='batch-test',state='queued',created=1,assembly_file='assembled.mp4',pause_requested=False)
        s.production_write(self.p,job);s.ACTIVE[self.p.name]='batch-test'
        calls=[]
        def submit(key,model,prompt,seconds,res,ratio,imgs,mode,voices,**kwargs):
            calls.append((model,seconds,res,ratio,prompt,[x.name for x in imgs]))
            return 'batch-task-'+str(len(calls))
        def download(key,tid,out):out.write_bytes(b'validated fake video');return out
        with patch.object(s.e,'submit',side_effect=submit),patch.object(s.e,'submit_extension',side_effect=AssertionError('Independent clips cannot extend')),patch.object(s.e,'copy_join',side_effect=AssertionError('Default cannot assemble')),patch.object(s.e,'status',return_value={'status':'done'}),patch.object(s.e,'download',side_effect=download):
            s.production_worker(self.p,'batch-test')
        saved=s.production_read(self.p)
        self.assertEqual(saved['state'],'done',saved.get('error'))
        self.assertEqual(len(calls),4)
        self.assertEqual([x[-1] for x in calls],[['perfume.png'],['shoe.png'],['watch.png'],['headphones.png']])
        self.assertEqual(calls[2][:4],('wan-3',8,'720p','16:9'))
        self.assertNotIn('perfume',calls[1][4])
        self.assertEqual([r['file'] for r in saved['scenes']],['Clip 1.mp4','Clip 2.mp4','Clip 3.mp4','Clip 4.mp4'])
        self.assertFalse((self.p/'Media'/'assembled.mp4').exists())
        self.assertAlmostEqual(saved['spent_estimate'],saved['estimated_cap'])
    def test_no_assembly_and_budget_validation(self):
        self.assertFalse(s.production_prepare(self.p,dict(self.payload,assemble=True))['assemble'])
        with self.assertRaises(ValueError):s.production_prepare(self.p,dict(self.payload,budget=.5))
        with self.assertRaises(ValueError):s.production_prepare(self.p,dict(self.payload,source='other.mp4'))
        with self.assertRaises(ValueError):s.production_prepare(self.p,dict(self.payload,clips=[{'prompt':'new clip','references':['other.mp4']}]))
        with self.assertRaises(ValueError):s.production_prepare(self.p,dict(self.payload,clips=[{'prompt':'new clip','seconds':99}]))
    def test_approval_and_duplicate_start(self):
        plan=s.production_prepare(self.p,self.payload)
        with self.assertRaises(ValueError):s.production_action(self.p,'start',self.payload)
        approved=dict(self.payload,confirm=True,approved_cap=plan['estimated_cap'])
        with patch.object(s,'production_start_worker') as start:
            job=s.production_action(self.p,'start',approved)
            self.assertEqual(s.production_action(self.p,'start',approved)['id'],job['id'])
            start.assert_called_once()
            job['state']='done';s.production_write(self.p,job)
            self.assertEqual(s.production_action(self.p,'start',approved)['id'],job['id'])
            start.assert_called_once()


class RenderSettingsTests(unittest.TestCase):
    def setUp(self):
        self.p=s.project(self.id().split('.')[-1][:65],create=True)
        for name in ['face.png','body.png','source.mp4']:(self.p/'Media'/name).write_bytes(b'test')
        self.prompt='DURATION: 30 seconds\nRESOLUTION: 480p\nFORMAT: 16:9\nDexy walks toward the creature.'
        self.old=s.clean_director(self.p,dict(action='video',prompt=self.prompt,references=['face.png','body.png'],seconds=30,resolution='480p',ratio='16:9',model='seedance-2.5',clip_number=1),[],self.prompt,auto_voice=False)
        self.settings=dict(model='seedance-2.5',seconds=20,resolution='1080p',ratio='9:16')
    def test_change_settings_retains_prompt_and_references_and_reprices(self):
        with patch.object(s,'director_plan') as director, patch.object(s,'start_director') as start:
            result=s.edited_proposal(self.p,self.old,{},render_settings=self.settings)
            self.assertEqual(result['prompt'],self.prompt)
            self.assertEqual(result['references'],['face.png','body.png'])
            self.assertEqual(result['clip_number'],1)
            self.assertEqual({k:result[k] for k in self.settings},self.settings)
            self.assertAlmostEqual(result['estimate'],20*s.e.MODELS['seedance-2.5']['1080p'])
            approved=s.edited_proposal(self.p,result,{'prompt':self.prompt})
            self.assertEqual(approved['estimate'],result['estimate'])
            self.assertEqual(approved['resolution'],'1080p')
            director.assert_not_called();start.assert_not_called()
    def test_engine_change_validates_all_existing_references(self):
        result=s.edited_proposal(self.p,self.old,{},render_settings=dict(model='seedance-2.0',seconds=15,resolution='720p',ratio='16:9'))
        self.assertEqual(result['references'],self.old['references'])
        with self.assertRaises(ValueError):
            s.edited_proposal(self.p,self.old,{},render_settings=dict(model='kling-3.0',seconds=15,resolution='720p',ratio='16:9'))
        for invalid in [dict(self.settings,seconds=31),dict(self.settings,resolution='8k'),dict(self.settings,seconds=True),dict(self.settings,ratio='invalid')]:
            with self.assertRaises(ValueError):s.edited_proposal(self.p,self.old,{},render_settings=invalid)
    def test_prompt_edits_cannot_silently_change_approved_settings(self):
        result=s.edited_proposal(self.p,self.old,{'prompt':'DURATION: 5 seconds\nRESOLUTION: 4k\nWalk.'})
        self.assertEqual(result['seconds'],30)
        self.assertEqual(result['resolution'],'480p')
        self.assertEqual(result['estimate'],self.old['estimate'])
    def test_native_extension_keeps_source_and_original_ratio(self):
        with patch.object(s.e,'info',return_value={'duration':20,'width':1920,'height':1080}):
            old=s.clean_director(self.p,dict(self.old,action='extend',source='source.mp4',context=10,direction='forward'),[],self.prompt,auto_voice=False)
            result=s.edited_proposal(self.p,old,{},render_settings=dict(self.settings,ratio='16:9'))
            self.assertEqual(result['source'],'source.mp4');self.assertEqual(result['context'],10)
            self.assertEqual(result['references'],self.old['references'])
            self.assertAlmostEqual(result['estimate'],s.e.extension_estimate(10,20,'1080p')[1])
            with self.assertRaises(ValueError):s.edited_proposal(self.p,old,{},render_settings=self.settings)
            with self.assertRaises(ValueError):s.edited_proposal(self.p,old,{},render_settings=dict(self.settings,ratio='16:9',model='seedance-2.0'))
    def test_saved_review_recovery_cannot_reopen_cancelled_or_approved(self):
        history=[{'role':'assistant','proposal':self.old},{'role':'user','text':'here is another image'}]
        self.assertEqual(s.restorable_proposal(history),0)
        self.assertIsNone(s.restorable_proposal(history+[{'approved_proposal':self.old}]))
        self.assertIsNone(s.restorable_proposal(history+[{'text':'Production proposal cancelled. No media generation started.'}]))
        self.assertIsNone(s.restorable_proposal(history+[{'task_id':'existing-paid-job'}]))



class LastChatExtensionTests(unittest.TestCase):
    def setUp(self):
        import json
        self.p=s.project(self.id().split('.')[-1][:65],create=True)
        for name in ['older.mp4','latest.mp4','unrelated.mp4','face.png','body.png','new-face.png']:
            (self.p/'Media'/name).write_bytes(b'test')
        self.rows=[
            dict(task_id='old-render',saved='older.mp4',clip_number=1,model='seedance-2.5'),
            dict(task_id='recent-unnumbered',saved='latest.mp4',model='seedance-2.5',resolution='1080p',ratio='16:9',production=dict(references=['face.png','body.png'],action='video')),
        ]
        (self.p/'jobs.jsonl').write_text('\n'.join(json.dumps(r) for r in self.rows)+'\n')
        self.history=[{'role':'assistant','text':'Earlier rendering','task_id':'old-render'},
                      {'role':'assistant','text':'Latest rendering','task_id':'recent-unnumbered'},
                      {'role':'user','text':'Uploaded a separate video','attachments':['unrelated.mp4']}]
        s.e.save_chat(self.p,self.history)

    def test_latest_chat_source_takes_priority_over_numbered_and_uploaded_video(self):
        command='Extend the last video in chat.\n[EXTEND CLIP 1 — NATIVE VIDEO EXTENSION]\nDexy approaches the creature.'
        role=s.role_selection(self.p,command,[s.target(self.p,'unrelated.mp4')],self.history)
        self.assertEqual(role['extension_source'],'latest.mp4')
        self.assertEqual(role['references'],['face.png','body.png'])
        self.assertEqual(role['visual_sources'],[])
        self.assertEqual(role['voice_sources'],[])
    def test_numbered_request_still_chooses_numbered_take(self):
        role=s.role_selection(self.p,'Extend clip 1',[],self.history)
        self.assertEqual(role['extension_source'],'older.mp4')
    def test_new_photo_supersedes_previous_reference_plates(self):
        role=s.role_selection(self.p,'Extend the last video in chat',[s.target(self.p,'new-face.png')],self.history)
        self.assertEqual(role['extension_source'],'latest.mp4')
        self.assertEqual(role['references'],['new-face.png'])
    def test_no_library_guess_when_chat_has_no_completed_video(self):
        with self.assertRaisesRegex(ValueError,'No completed saved video'):
            s.role_selection(self.p,'Extend the last video in chat',[],[{'role':'user','text':'uploaded','attachments':['unrelated.mp4']}])
    def test_output_only_chat_video_can_be_selected(self):
        h=self.history+[{'role':'assistant','text':'Saved edited take','outputs':['unrelated.mp4']}]
        self.assertEqual(s.last_chat_video(self.p,h)[0].name,'unrelated.mp4')
    def send(self,text):
        run={}
        with patch.object(s.e,'info',return_value={'duration':30,'width':1920,'height':1080}),patch.object(s,'direct_extension_acting',side_effect=lambda p,plan,*args:plan),patch.object(s,'start_director') as started:
            s.Handler.handle_chat(s.DetachedChat(run),self.p,dict(mode='director',text=text,files=[]))
            started.assert_not_called()
        return s.e.read_chat(self.p)[-1]
    def test_chat_source_selection_survives_followup_numbered_template(self):
        first=self.send('Extend the last video in chat')
        self.assertEqual(first['voice_extension']['extension_source'],'latest.mp4')
        second=self.send('[EXTEND CLIP 1 — NATIVE VIDEO EXTENSION]\nDURATION: 30 seconds\nDexy carefully approaches the creature, whose eyes are filled with sorrow. He opens his hand and studies the animal before it moves toward the valley.')
        self.assertEqual(second['proposal']['source'],'latest.mp4')
        self.assertEqual(second['proposal']['references'],['face.png','body.png'])
        self.assertEqual(second['proposal']['resolution'],'1080p')
        self.assertTrue(second.get('approval'))
    def test_correcting_failed_numbered_lookup_reuses_saved_scene(self):
        failed=self.send('[EXTEND CLIP 19]\nDURATION: 30 seconds\nDexy carefully approaches the creature, whose eyes are filled with sorrow. He opens his hand and studies the animal before it moves toward the valley.')
        self.assertTrue(failed['voice_extension']['awaiting_selection'])
        corrected=self.send('Extend the last video in chat')
        self.assertEqual(corrected['proposal']['source'],'latest.mp4')
        self.assertIn('Dexy carefully approaches',corrected['proposal']['prompt'])
        self.assertTrue(corrected.get('approval'))


class NativeSourceAspectTests(unittest.TestCase):
    def setUp(self):
        self.p=s.project(self.id().split('.')[-1][:65],create=True)
        self.source=self.p/'Media'/'source.mp4';self.source.write_bytes(b'fake source')
    def test_native_source_geometry_overrides_prompt_and_old_metadata(self):
        prompt='FORMAT: 16:9\nDURATION: 20 seconds\nDexy follows the creature.'
        plan=dict(action='extend',source='source.mp4',context=10,seconds=20,ratio='16:9',resolution='480p',references=[],prompt=prompt)
        with patch.object(s.e,'info',return_value={'duration':20,'width':480,'height':854,'display_ratio':480/854}):
            checked=s.clean_director(self.p,plan,[],prompt,auto_voice=False)
            self.assertEqual(checked['ratio'],'9:16')
            self.assertEqual(checked['source_dimensions'],{'width':480,'height':854})
            self.assertIn('FORMAT: 9:16',checked['prompt'])
            self.assertIn('Dexy follows the creature.',checked['prompt'])
            settings=dict(model='seedance-2.5',seconds=30,resolution='720p',ratio='9:16')
            edited=s.edited_proposal(self.p,checked,{},render_settings=settings)
            self.assertEqual(edited['ratio'],'9:16')
            self.assertEqual(edited['resolution'],'720p')
            with self.assertRaises(ValueError):s.edited_proposal(self.p,checked,{},render_settings=dict(settings,ratio='16:9'))
    def test_new_generation_aspect_remains_user_editable(self):
        prompt='FORMAT: 9:16\nDexy follows the creature.'
        old=s.clean_director(self.p,dict(action='video',prompt=prompt,model='seedance-2.5',ratio='9:16',resolution='480p',seconds=20,references=[]),[],prompt)
        result=s.edited_proposal(self.p,old,{},render_settings=dict(model='seedance-2.5',seconds=20,resolution='480p',ratio='16:9'))
        self.assertEqual(result['ratio'],'16:9')
    def test_real_geometry_from_media(self):
        import subprocess
        source=self.p/'Media'/'portrait.mp4'
        subprocess.run([s.e.FF,'-hide_banner','-loglevel','error','-y','-f','lavfi','-i','color=blue:s=360x640:r=25','-t','1','-c:v','libx264',str(source)],check=True)
        meta=s.e.info(source)
        self.assertEqual((meta['width'],meta['height']),(360,640))
        self.assertEqual(s.e.source_video_ratio(meta),'9:16')
    def test_unreadable_geometry_does_not_inherit_prompt(self):
        with patch.object(s.e,'info',return_value={'duration':20}):
            with self.assertRaisesRegex(ValueError,'actual source video dimensions'):
                s.clean_director(self.p,dict(action='extend',source='source.mp4',context=10,seconds=20,ratio='16:9',resolution='480p',references=[]),[],'FORMAT: 16:9',auto_voice=False)


class RemoveProposalReferenceTests(unittest.TestCase):
    def setUp(self):
        self.p=s.project(self.id().split('.')[-1][:65],create=True)
        for n in ('creature.png','face.png','body.png','wardrobe.png','source.mp4','context.mp4'):
            (self.p/'Media'/n).write_bytes(b'test')
        self.p0=s.clean_director(self.p,dict(action='video',model='seedance-2.5',seconds=30,resolution='480p',ratio='9:16',
            references=['creature.png','face.png','body.png','wardrobe.png'],prompt='Use @Image1 as creature, @Image 2 as face, @Image 3 as body and @Image4 as wardrobe.'),[],'',auto_voice=False)
    def remove(self,plan,label,name,kind='image',**kw):
        return s.remove_proposal_reference(self.p,plan,dict(label=label,file=name,kind=kind,**kw))
    def test_removing_body_reference_renumbers_remaining_tags_and_keeps_original(self):
        with patch.object(s,'director_plan') as director,patch.object(s,'start_director') as started:
            updated=self.remove(self.p0,'@Image 3','body.png')
            self.assertEqual(updated['references'],['creature.png','face.png','wardrobe.png'])
            self.assertIn('@Image 3 as wardrobe',updated['prompt'])
            self.assertIn('(reference removed; use written scene description) as body',updated['prompt'])
            self.assertNotIn('@Image4',updated['prompt'])
            self.assertEqual(updated['estimate'],self.p0['estimate'])
            self.assertTrue((self.p/'Media'/'body.png').exists())
            self.assertEqual(self.p0['references'],['creature.png','face.png','body.png','wardrobe.png'])
            director.assert_not_called();started.assert_not_called()
    def test_stale_reference_id_rejected(self):
        with self.assertRaises(ValueError):self.remove(self.p0,'@Image 2','body.png')
    def test_missing_optional_file_can_be_removed(self):
        (self.p/'Media'/'body.png').unlink()
        changed=self.remove(self.p0,'@Image 3','body.png')
        self.assertNotIn('body.png',changed['references'])
    def test_pending_prompt_edits_retained_and_labels_reindexed(self):
        updated=self.remove(self.p0,'@Image 3','body.png',prompt='Dexy walks. Keep @Image4 as the wardrobe.')
        self.assertEqual(updated['prompt'],'Dexy walks. Keep @Image 3 as the wardrobe.')
    def test_native_source_protected_optional_visual_reference_removable(self):
        meta={'duration':10,'width':480,'height':854}
        with patch.object(s.e,'info',return_value=meta):
            plan=s.clean_director(self.p,dict(action='extend',source='source.mp4',context=10,references=['face.png','context.mp4'],visual_sources=['context.mp4'],seconds=20,ratio='16:9',resolution='480p',prompt='Use @Video 1 with @Video2.'),[],'',auto_voice=False)
            with self.assertRaisesRegex(ValueError,'cannot be removed'):self.remove(plan,'@Video 1','source.mp4','video')
            updated=self.remove(plan,'@Video 2','context.mp4','video')
            self.assertEqual(updated['source'],'source.mp4')
            self.assertEqual(updated['visual_sources'],[])
            self.assertEqual(updated['references'],['face.png'])
            self.assertLess(updated['estimate'],plan['estimate'])
            self.assertIn('@Video 1',updated['prompt'])
            self.assertIn('reference removed',updated['prompt'])
    def test_planned_image_removal_and_no_reference_generation_charge(self):
        draft=dict(self.p0,images=[{'name':'plate A','prompt':'Create a portrait','references':['face.png']},{'name':'plate B','prompt':'Create another portrait','references':['body.png']}])
        plan=s.edited_proposal(self.p,draft,{})
        result=self.remove(plan,'@Image 5','plate A','planned_image')
        self.assertEqual([x['name'] for x in result['images']],['plate B'])
        self.assertLess(result['estimate'],plan['estimate'])
    def test_removing_existing_image_also_removes_planned_image_input(self):
        draft=dict(self.p0,images=[{'name':'plate A','prompt':'Follow @Image1 and @Image2.','references':['body.png','face.png']}])
        plan=s.edited_proposal(self.p,draft,{})
        result=self.remove(plan,'@Image 3','body.png')
        self.assertEqual(result['images'][0]['references'],['face.png'])
        self.assertIn('reference removed',result['images'][0]['prompt'])
        self.assertIn('@Image 1',result['images'][0]['prompt'])
    def test_new_proposal_invalidates_old_approval(self):
        old=s.proposal_item(self.p,self.p0)
        changed=self.remove(self.p0,'@Image 3','body.png')
        new=s.proposal_item(self.p,changed)
        with self.assertRaises(ValueError):s.get_proposal(self.p,old['approval'])
        self.assertNotIn('body.png',s.get_proposal(self.p,new['approval'])['references'])
    def test_exact_frame_mode_references_not_removable(self):
        plan=s.clean_director(self.p,dict(action='video',input_mode='first',model='seedance-2.5',seconds=5,resolution='480p',ratio='9:16',references=['face.png'],prompt='Walk.'),[],'',auto_voice=False)
        with self.assertRaisesRegex(ValueError,'cannot be removed'):self.remove(plan,'First frame','face.png')

class MediaRenameTests(unittest.TestCase):
    def setUp(self):
        self.p=s.project(self.id().split('.')[-1][:65],create=True)
        self.original=self.p/'Media'/'generated_abc.png'
        self.original.write_bytes(b'original media')
        (self.p/'Media'/'other.png').write_bytes(b'other media')
        (self.p/'Voices'/'voice.wav').write_bytes(b'original voice')

    def test_rename_keeps_media_identity_and_existing_references(self):
        s.remember(self.p,'Actor',['generated_abc.png'])
        before=s.target(self.p,'generated_abc.png').stat()
        renamed=s.rename_media(self.p,'generated_abc.png','Dexy – Winter Wardrobe')
        self.assertEqual(renamed,{'name':'generated_abc.png','display_name':'Dexy – Winter Wardrobe.png'})
        asset=next(f for f in s.files(self.p) if f['name']=='generated_abc.png')
        self.assertEqual(asset['display_name'],renamed['display_name'])
        self.assertIn('file=generated_abc.png',asset['url'])
        self.assertEqual(s.target(self.p,'generated_abc.png').read_bytes(),b'original media')
        self.assertEqual(self.original.stat().st_mtime_ns,before.st_mtime_ns)
        self.assertEqual(s.production_catalog(self.p),{'Actor':['generated_abc.png']})
        rows,warnings=s.global_library([self.p.name])
        self.assertFalse(warnings)
        self.assertEqual(next(f for f in rows if f['name']=='generated_abc.png')['display_name'],renamed['display_name'])

    def test_invalid_duplicate_and_extension_inputs(self):
        for name in ('','  ','../not-a-name','bad\\path','bad\nname','other.png','x'*121):
            with self.subTest(name=name),self.assertRaises(ValueError):
                s.rename_media(self.p,'generated_abc.png',name)
        self.assertEqual(s.rename_media(self.p,'generated_abc.png','Mother.png')['display_name'],'Mother.png')
        self.assertEqual(s.rename_media(self.p,'voice.wav','Dexy voice')['display_name'],'Dexy voice.wav')
        with self.assertRaises(ValueError):s.rename_media(self.p,'missing.png','No')
        self.assertEqual(s.rename_media(self.p,'generated_abc.png','generated_abc.png')['display_name'],'generated_abc.png')
        self.assertNotIn('generated_abc.png',s.media_display_names(self.p))

    def test_labels_are_project_scoped_and_archive_with_project(self):
        s.rename_media(self.p,'generated_abc.png','Mother Creature')
        other=s.project('Other Rename Test Project',create=True)
        (other/'Media'/'generated_abc.png').write_bytes(b'unrelated')
        self.assertEqual(s.files(other)[0]['display_name'],'generated_abc.png')
        archived=s.trash_project(self.p)
        restored=s.restore_project(archived)
        p=s.project(restored)
        self.assertEqual(s.media_display_names(p)['generated_abc.png'],'Mother Creature.png')

if __name__=='__main__':unittest.main()
