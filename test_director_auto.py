"""Director continuation approval, reuse and durable queue — no provider calls."""
import os, tempfile, unittest, json
from unittest.mock import patch
os.environ['DEXY_DATA_DIR']=tempfile.mkdtemp(prefix='dexy-auto-director-')
import studio_web as s

class DirectorAutoTests(unittest.TestCase):
    def setUp(self):
        self.p=s.project(self.id().split('.')[-1][:65],create=True)
        for n in ('Clip 6.mp4','Dexy face.png','Dexy body.png','unused older.png'):(self.p/'Media'/n).write_bytes(b'test')
        self.patches=[patch.dict(s.KEYS,{'argo':'offline-test'}),patch.object(s.e,'info',return_value={'duration':30,'fps':25,'audio':True}),patch.object(s,'append_visual_context',return_value={'inspected':[],'omitted':[]})]
        for x in self.patches:x.start();self.addCleanup(x.stop)
        s.production_record(self.p,{'task_id':'old-six','clip_number':6,'saved':'Clip 6.mp4','kind':'generation','model':'seedance-2.5','seconds':30,'resolution':'720p','ratio':'16:9','prompt':'CLIP 6. Dexy waits near the waterfall.','production':{'references':['Dexy face.png','Dexy body.png'],'prompt':'CLIP 6. Dexy waits near the waterfall.','seconds':30,'ratio':'16:9'}})
        self.script='CLIP 7 [EXTEND] — mountain\nDexy moves carefully beside the creature along the trail. Keep the existing wardrobe and voice.\n\nCLIP 8 [NEW] — town\nA new character Mira waits under a tree in town, then waves to Dexy.'
        s.e.save_chat(self.p,[{'role':'user','text':self.script}])
        self.obj={'scenes':[{'number':7,'mode':'new','seconds':20,'prompt':'wrong','new_references':[]},{'number':8,'mode':'extend','seconds':30,'prompt':'wrong','new_references':['Mira']}],'new_references':[{'name':'Mira','prompt':'Portrait of a new character, Mira in a gray coat, natural lighting.'},{'name':'Dexy','prompt':'Unwanted recreation'}],'guidance':'Natural sound, retain all existing cast identities.'}
    def plan(self):
        with patch.object(s,'director_request',return_value=json.dumps(self.obj)):
            item=s.director_auto_plan(self.p,'Build the rest of the clips',[],s.e.read_chat(self.p))
        s.e.save_chat(self.p,s.e.read_chat(self.p)+[item])
        return item['director_auto_proposal']
    def payload(self,plan,**kw):
        return s.director_auto_payload(self.p,dict(proposal_id=plan['id'],**kw))
    def test_intent(self):
        for phrase in ('Build the rest of the clips','auto-continue','Finish the remaining movie','Generate clips 7 through 8'):self.assertTrue(s.director_auto_intent(phrase))
        for phrase in ('Clip 7','How do I build the rest?','Do not build the rest'):self.assertFalse(s.director_auto_intent(phrase))
    def test_existing_references_exact_script_and_clip_modes(self):
        plan=self.plan()
        self.assertEqual(plan['references'],['Dexy face.png','Dexy body.png'])
        self.assertEqual([x['mode'] for x in plan['scenes']],['extend','new'])
        self.assertTrue(plan['scenes'][0]['prompt'].startswith('CLIP 7 [EXTEND]'))
        self.assertNotIn('wrong',plan['scenes'][0]['prompt'])
        self.assertEqual([x['name'] for x in plan['new_references']],['Mira'])
        payload=self.payload(plan,new_references=['Mira'])
        job=s.production_prepare(self.p,payload)
        self.assertEqual([r['seconds'] for r in job['scenes']],[20,30])
        self.assertAlmostEqual(job['estimated_cap'],s.e.extension_estimate(20,20,'720p')[1]+30*s.e.MODELS['seedance-2.5']['720p']+s.e.IMAGE_RATES['gpt-image-2'])
        with self.assertRaises(ValueError):s.production_action(self.p,'start',payload)
        with self.assertRaises(ValueError):self.payload(plan,ratio='9:16')
        self.assertEqual(s.production_prepare(self.p,self.payload(plan,ratio='9:16',clip_modes={'7':'new'}))['ratio'],'9:16')
    def test_no_new_reference_without_approval(self):
        job=s.production_prepare(self.p,self.payload(self.plan()))
        self.assertEqual(job['new_references'],[])
    def test_reference_generated_once_and_only_used_in_relevant_clip(self):
        job=s.production_prepare(self.p,self.payload(self.plan(),new_references=['Mira']))
        job.update(id='director-auto-test',state='queued',pause_requested=False,assembly_file='unused.mp4');s.production_write(self.p,job)
        calls=[]
        def image(p,item,key):
            calls.append(('image',item['name']));(p/'Media'/'Mira.png').write_bytes(b'test');return 'Mira.png'
        def ext(key,path,prompt,sec,res,direction,context,refs,voices,generate_audio,**kw):
            calls.append(('extend',path.name,[x.name for x in refs]));return 'auto-seven'
        def fresh(key,model,prompt,sec,res,ratio,imgs,mode,voices,**kw):
            calls.append(('new',[x.name for x in imgs]));return 'auto-eight'
        def download(key,tid,out):out.write_bytes(b'fake');return out
        with patch.object(s,'director_image',side_effect=image),patch.object(s.e,'submit_extension',side_effect=ext),patch.object(s.e,'submit',side_effect=fresh),patch.object(s.e,'status',return_value={'status':'done'}),patch.object(s.e,'download',side_effect=download):
            s.production_worker(self.p,job['id'])
        result=s.production_read(self.p)
        self.assertEqual(result['state'],'done',result.get('error'))
        self.assertEqual(calls,[('image','Mira'),('extend','Clip 6.mp4',['Dexy face.png','Dexy body.png']),('new',['Dexy face.png','Dexy body.png','Mira.png'])])
        self.assertEqual(result['new_references'][0]['file'],'Mira.png')
        self.assertAlmostEqual(result['spent_estimate'],result['estimated_cap'])
    def test_image_uncertainty_no_retry(self):
        job=s.production_prepare(self.p,self.payload(self.plan(),new_references=['Mira']))
        job.update(id='director-auto-test',state='queued',pause_requested=False,assembly_file='unused.mp4');s.production_write(self.p,job)
        def timed_out(p,item,key):
            item['_checkpoint']('provider')
            raise TimeoutError('uncertain')
        with patch.object(s,'director_image',side_effect=timed_out) as mock:
            s.production_worker(self.p,job['id']);s.production_worker(self.p,job['id'])
        self.assertEqual(mock.call_count,1)
        self.assertEqual(s.production_read(self.p)['state'],'uncertain')


    def voice_job(self,metadata=True):
        self.script='CLIP 7 [EXTEND] — mountain\nSandra: Please come back before the mountain closes.\nDexy: I will return when the snow has stopped.\n\nCLIP 8 [NEW] — town\nSandra: I knew you would come back.\nDexy watches Mira near the tree.'
        s.e.save_chat(self.p,[{'role':'user','text':self.script}])
        self.obj['scenes'][0].update(speakers=['Sandra','Dexy'])
        self.obj['scenes'][1].update(speakers=['Sandra'])
        self.obj['historical_voice_sources']=[{'name':'Sandra','clips':[6]}]
        # Include exact named dialogue in the original Clip 6 record.
        s.production_record(self.p,{'task_id':'old-six','clip_number':6,'saved':'Clip 6.mp4','kind':'generation','model':'seedance-2.5','seconds':30,'resolution':'720p','ratio':'16:9','prompt':'CLIP 6. Sandra waits.\nSandra: I have been waiting for you.\nDexy: The road was dangerous.','production':{'references':['Dexy face.png','Dexy body.png']}})
        plan=self.plan()
        self.assertIn('Sandra',plan['voice_sources'])
        job=s.production_prepare(self.p,self.payload(plan))
        job.update(id='director-voice-test',state='queued',pause_requested=False,assembly_file='unused.mp4');s.production_write(self.p,job)
        return job

    def test_exact_dialogue_mapping(self):
        text='Sandra: I have been waiting for you.\nDexy: The road was dangerous.'
        mapping=s.director_dialogue_map(text,['Sandra','Dexy'],[{'speaker':'Sandra','text':'The road was dangerous.'}])
        self.assertEqual(mapping['Sandra'],['I have been waiting for you.'])
        self.assertEqual(mapping['Dexy'],['The road was dangerous.'])

    def test_script_matched_prior_voice_is_attached_to_both_renders(self):
        import wave,struct
        job=self.voice_job();calls=[]
        def extract(source,start,end,out,clean):
            with wave.open(str(out),'wb') as f:
                f.setnchannels(1);f.setsampwidth(2);f.setframerate(24000);f.writeframes(struct.pack('<h',800)*72000)
        def identify(p,source,aliases,*args,**kw):
            calls.append(('analyze',source.name,aliases,kw['extra_context']['director_voice_mapping']))
            return [{'alias':'Sandra','start':3,'end':6,'confirmed':True,'matched_dialogue':'I have been waiting for you.','heard_words':'I have been waiting for you','reason':'Words match Sandra script.'},{'alias':'Dexy','start':8,'end':11,'confirmed':True,'matched_dialogue':'The road was dangerous.','heard_words':'The road was dangerous','reason':'Words match Dexy script.'}],30
        def ext(key,path,prompt,sec,res,direction,context,refs,voices,generate_audio,**kw):
            calls.append(('extend',[x.name for x in voices],prompt));return 'voice-seven'
        def fresh(key,model,prompt,sec,res,ratio,imgs,mode,voices,**kw):
            calls.append(('new',[x.name for x in voices],prompt));return 'voice-eight'
        def download(key,tid,out):out.write_bytes(b'fake');return out
        with patch.object(s,'identify_voice_segments',side_effect=identify),patch.object(s.e,'extract_voice',side_effect=extract),patch.object(s.e,'submit_extension',side_effect=ext),patch.object(s.e,'submit',side_effect=fresh),patch.object(s.e,'status',return_value={'status':'done'}),patch.object(s.e,'download',side_effect=download):
            s.production_worker(self.p,job['id'])
        result=s.production_read(self.p)
        self.assertEqual(result['state'],'done',result.get('error'))
        self.assertEqual([x[0] for x in calls],['analyze','extend','new'])
        self.assertEqual(calls[0][1],'Clip 6.mp4')
        self.assertEqual(len(calls[1][1]),2)
        self.assertEqual(len(calls[2][1]),1)
        self.assertIn(calls[2][1][0],calls[1][1])
        self.assertIn('exclusively Sandra',calls[1][2])
        self.assertEqual(result['voice_locks']['Sandra']['clip'],6)
        self.assertIn(result['voice_locks']['Sandra']['file'],s.memory(self.p)['Sandra'])

    def test_reject_wrong_spoken_line(self):
        job=self.voice_job()
        attempt={'file':'Clip 6.mp4','number':6,'prompt':'Sandra: I have been waiting for you.','aliases':['Sandra'],'dialogue_map':{'Sandra':['I have been waiting for you.']}}
        with patch.object(s,'identify_voice_segments',return_value=([{'alias':'Sandra','start':1,'end':4,'confirmed':True,'matched_dialogue':'I have been waiting for you.','heard_words':'The road was dangerous.'}],30)),patch.object(s.e,'extract_voice') as extract:
            found,warnings=s.director_voice_extract(self.p,job,attempt)
        self.assertFalse(found)
        self.assertTrue(warnings)
        extract.assert_not_called()

    def test_new_character_uses_previous_completed_clip_when_they_recur(self):
        job=self.voice_job()
        job['voice_sources']={}
        job['scenes'][0].update(state='done',file='Clip 6.mp4')
        attempt=s.director_voice_next(self.p,job,1)
        self.assertEqual(attempt['file'],'Clip 6.mp4')
        self.assertEqual(attempt['aliases'],['Sandra'])
        self.assertIn('Please come back before the mountain closes.',attempt['dialogue_map']['Sandra'])

    def test_existing_named_voice_prevents_analysis_and_is_not_sent_for_other_speakers(self):
        import wave,struct
        job=self.voice_job()
        f=self.p/'Voices'/'Sandra.wav'
        with wave.open(str(f),'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(struct.pack('<h',800)*72000)
        s.remember(self.p,'Sandra',[f.name]);job['references'].append(f.name)
        job['scenes'][0]['speakers']=['Sandra']
        self.assertIsNone(s.director_voice_next(self.p,job,0))
        self.assertEqual(job['voice_locks']['Sandra']['file'],f.name)
        self.assertIn(f.name,s.director_voice_refs(self.p,job,job['scenes'][0]))
        self.assertNotIn(f.name,s.director_voice_refs(self.p,job,dict(job['scenes'][1],speakers=['Dexy'])))

    def test_resume_reconciles_voice_corrected_after_approval(self):
        import wave,struct
        job=self.voice_job()
        job['scenes'][0].update(state='done',file='Clip 6.mp4',task_id='saved-seven')
        job['spent_estimate']=1.23
        job.update(state='paused',error='Clip 8: voice verification is incomplete for Sandra. No video submitted.')
        old=self.p/'Voices'/'old-sandra.wav'
        old.write_bytes(b'old voice')
        job['voice_locks']['Sandra']={'file':old.name}
        job['references'].append(old.name)
        s.production_write(self.p,job)
        f=self.p/'Voices'/'corrected-sandra.wav'
        with wave.open(str(f),'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(struct.pack('<h',800)*72000)
        s.remember(self.p,'Sandra',[f.name])
        with patch.object(s,'production_start_worker') as start:
            result=s.production_action(self.p,'resume',{'id':job['id']})
        self.assertEqual(result['state'],'queued')
        start.assert_called_once()
        self.assertEqual(result['scenes'][0],job['scenes'][0])
        self.assertEqual(result['spent_estimate'],1.23)
        self.assertEqual(result['estimated_cap'],job['estimated_cap'])
        self.assertEqual(result['voice_locks']['Sandra']['file'],f.name)
        self.assertIn(f.name,s.director_voice_refs(self.p,result,result['scenes'][1]))
        self.assertNotIn(old.name,s.director_voice_refs(self.p,result,result['scenes'][1]))

    def test_resume_imports_new_named_voice_not_in_original_reference_list(self):
        import wave,struct
        job=self.voice_job()
        job['scenes'][0]['speakers']=['Sandra']
        job.update(state='paused',error='Clip 7: voice verification is incomplete for Sandra. No video submitted.')
        f=self.p/'Voices'/'new-sandra.wav'
        with wave.open(str(f),'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(24000);w.writeframes(struct.pack('<h',800)*72000)
        s.remember(self.p,'Sandra',[f.name]);s.production_write(self.p,job)
        self.assertNotIn(f.name,job['references'])
        with patch.object(s,'production_start_worker') as start:
            result=s.production_action(self.p,'resume',{'id':job['id']})
        self.assertEqual(result['state'],'queued')
        self.assertIn(f.name,result['references'])
        self.assertEqual(result['voice_locks']['Sandra']['file'],f.name)
        start.assert_called_once()

    def test_resume_does_not_submit_if_corrected_voice_is_invalid(self):
        job=self.voice_job()
        job.update(state='paused',error='Clip 7: voice verification is incomplete for Sandra. No video submitted.')
        f=self.p/'Voices'/'bad.wav';f.write_bytes(b'not a wave')
        s.remember(self.p,'Sandra',[f.name]);s.production_write(self.p,job)
        with patch.object(s,'production_start_worker') as start:
            result=s.production_action(self.p,'resume',{'id':job['id']})
        self.assertEqual(result['state'],'paused')
        self.assertIn('Sandra',result['error'])
        self.assertIn('No video submitted',result['error'])
        start.assert_not_called()

    def test_quality_guard_counts_the_actual_source_chain(self):
        for name in ('Clip 4.mp4','Clip 5.mp4','Original face master.png'):
            (self.p/'Media'/name).write_bytes(b'test')
        s.production_record(self.p,{'task_id':'old-four','clip_number':4,'saved':'Clip 4.mp4','kind':'generation','model':'seedance-2.5','prompt':'CLIP 4. Start the mountain scene.','production':{'action':'video','references':['Original face master.png']}})
        s.production_record(self.p,{'task_id':'old-five','clip_number':5,'saved':'Clip 5.mp4','kind':'extension','source':'Clip 4.mp4','model':'seedance-2.5','prompt':'CLIP 5. Continue the mountain scene.'})
        s.production_record(self.p,{'task_id':'old-six','clip_number':6,'saved':'Clip 6.mp4','kind':'extension','source':'Clip 5.mp4','model':'seedance-2.5'})
        depth,root=s.director_extension_lineage(self.p,'Clip 6.mp4')
        self.assertEqual(depth,2)
        self.assertEqual(root['references'],['Original face master.png'])
        plan=self.plan()
        self.assertEqual(plan['source_extension_depth'],2)
        self.assertIn('Original face master.png',plan['references'])
        job=s.production_prepare(self.p,self.payload(plan))
        first=job['scenes'][0]
        self.assertEqual(first['requested_mode'],'extend')
        self.assertEqual(first['render_mode'],'new')
        self.assertIn('2 consecutive',first['quality_reset'])
        self.assertEqual(job['source'],None)
        self.assertIn('QUALITY RESET',s.production_prompt(job,0))
        self.assertIn('CLIP 7 [EXTEND]',s.production_prompt(job,0))
        self.assertIn('same time and location',s.production_prompt(job,0))
        self.assertAlmostEqual(job['estimated_cap'],50*s.e.MODELS['seedance-2.5']['720p'])
        disabled=s.production_prepare(self.p,self.payload(plan,max_native_chain=0))
        self.assertEqual(disabled['scenes'][0]['render_mode'],'extend')
        self.assertEqual(disabled['source'],'Clip 6.mp4')
        self.assertEqual(s.production_prepare(self.p,self.payload(plan,ratio='9:16'))['ratio'],'9:16')

    def test_quality_guard_restarts_chain_and_respects_new_scene(self):
        rows=[{'number':n} for n in range(7,14)]
        modes={str(n):'extend' for n in range(7,14)}
        modes['11']='new'
        effective,resets=s.director_extension_guard(modes,0,2,rows)
        self.assertEqual(list(effective.values()),['extend','extend','new','extend','new','extend','extend'])
        self.assertEqual(list(resets),['9'])
        effective,resets=s.director_extension_guard(modes,None,2,rows)
        self.assertEqual(effective['7'],'new')
        self.assertIn('unverified',resets['7'])
        with self.assertRaises(ValueError):s.director_extension_guard(modes,0,3,rows)

    def test_boundary_frame_passes_with_master_on_quality_reset_only_same_scene(self):
        self.obj['scenes'][0]['reference_files']=['Dexy face.png','Dexy body.png']
        self.obj['scenes'][1]['reference_files']=['Dexy face.png','Dexy body.png']
        # Previous lineage is already one extension; next EXTEND triggers reset.
        self.obj['scenes'][0]['same_scene']=True
        plan=self.plan()
        job=s.production_prepare(self.p,self.payload(plan,max_native_chain=1,clip_modes={'7':'extend','8':'extend'}))
        job.update(id='director-boundary-test',state='queued',pause_requested=False,assembly_file='unused.mp4');s.production_write(self.p,job)
        calls=[]
        def extract(path,out):
            out.write_bytes(b'synthetic frame');return 'last'
        def ext(key,path,prompt,sec,res,direction,context,refs,voices,generate_audio,**kw):
            calls.append(('extend',[x.name for x in refs],prompt));return 'boundary-seven'
        def fresh(key,model,prompt,sec,res,ratio,imgs,mode,voices,**kw):
            calls.append(('new',[x.name for x in imgs],prompt));return 'boundary-eight'
        def download(key,tid,out):out.write_bytes(b'fake');return out
        with patch.object(s.e,'last_usable_frame',side_effect=extract),patch.object(s.e,'submit_extension',side_effect=ext),patch.object(s.e,'submit',side_effect=fresh),patch.object(s.e,'status',return_value={'status':'done'}),patch.object(s.e,'download',side_effect=download):
            s.production_worker(self.p,job['id'])
        result=s.production_read(self.p)
        self.assertEqual(result['state'],'done',result.get('error'))
        self.assertEqual([x[0] for x in calls],['extend','new'])
        self.assertEqual(calls[0][1][:2],['Dexy face.png','Dexy body.png'])
        self.assertEqual(calls[1][1][:2],['Dexy face.png','Dexy body.png'])
        self.assertTrue(calls[0][1][-1].startswith('reference_boundary_'))
        self.assertTrue(calls[1][1][-1].startswith('reference_boundary_'))
        self.assertNotEqual(calls[0][1][-1],calls[1][1][-1])
        self.assertEqual(result['scenes'][1]['record']['boundary_reference']['source_file'],result['scenes'][0]['file'])
        self.assertIn('BOUNDARY STILL',calls[1][2])
        self.assertEqual(len(calls),2)

    def test_new_scene_omits_boundary_even_after_a_continuation(self):
        plan=self.plan()
        job=s.production_prepare(self.p,self.payload(plan))
        job.update(id='director-new-scene-test',state='queued',pause_requested=False,assembly_file='unused.mp4');s.production_write(self.p,job)
        calls=[]
        def extract(path,out):
            out.write_bytes(b'frame');return 'last'
        def ext(key,path,prompt,sec,res,direction,context,refs,voices,generate_audio,**kw):
            calls.append([x.name for x in refs]);return 'new-scene-seven'
        def fresh(key,model,prompt,sec,res,ratio,imgs,mode,voices,**kw):
            calls.append([x.name for x in imgs]);return 'new-scene-eight'
        def download(key,tid,out):out.write_bytes(b'fake');return out
        with patch.object(s.e,'last_usable_frame',side_effect=extract) as extraction,patch.object(s.e,'submit_extension',side_effect=ext),patch.object(s.e,'submit',side_effect=fresh),patch.object(s.e,'status',return_value={'status':'done'}),patch.object(s.e,'download',side_effect=download):
            s.production_worker(self.p,job['id'])
        result=s.production_read(self.p)
        self.assertEqual(result['state'],'done',result.get('error'))
        self.assertEqual(extraction.call_count,1)
        self.assertTrue(any(x.startswith('reference_boundary_') for x in calls[0]))
        self.assertFalse(any(x.startswith('reference_boundary_') for x in calls[1]))
        self.assertNotIn('boundary_reference',result['scenes'][1]['record'])

    def test_quality_reset_submits_fresh_without_old_video(self):
        plan=self.plan()
        job=s.production_prepare(self.p,self.payload(plan,max_native_chain=1,clip_modes={'7':'extend','8':'extend'}))
        job.update(id='director-chain-test',state='queued',pause_requested=False,assembly_file='unused.mp4');s.production_write(self.p,job)
        calls=[]
        def ext(key,path,prompt,sec,res,direction,context,refs,voices,generate_audio,**kw):
            calls.append(('extend',path.name,[x.name for x in refs],prompt));return 'chain-seven'
        def fresh(key,model,prompt,sec,res,ratio,imgs,mode,voices,**kw):
            calls.append(('new',[x.name for x in imgs],prompt));return 'chain-eight'
        def download(key,tid,out):out.write_bytes(b'fake');return out
        with patch.object(s.e,'submit_extension',side_effect=ext),patch.object(s.e,'submit',side_effect=fresh),patch.object(s.e,'status',return_value={'status':'done'}),patch.object(s.e,'download',side_effect=download):
            s.production_worker(self.p,job['id'])
        result=s.production_read(self.p)
        self.assertEqual(result['state'],'done',result.get('error'))
        self.assertEqual([x[0] for x in calls],['extend','new'])
        self.assertEqual(calls[0][2],calls[1][1])
        self.assertIn('QUALITY RESET',calls[1][2])
        self.assertTrue(result['scenes'][1]['quality_reset'])
