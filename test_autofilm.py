"""Offline AutoFilm tests. No real provider requests or paid jobs."""
import json, os, shutil, tempfile, unittest, wave, math
from array import array
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack
from PIL import Image
os.environ.setdefault('DEXY_DATA_DIR',tempfile.mkdtemp(prefix='dexy-autofilm-tests-'))
import studio_web as s
import autofilm as af

class AutoFilmTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=patch.object(s,'ROOT',Path(self.temp.name));self.root.start();self.addCleanup(self.root.stop)
        self.keys=patch.dict(s.KEYS,{'argo':'offline-test','ai':'','gemini':''});self.keys.start();self.addCleanup(self.keys.stop)
        self.af=af.AutoFilm(s,poll_delay=0)
        self.p=s.project('New Movie',True)
        self.library=s.project('Cast Library',True)
        self.original=self.library/'Media'/'Dexy Original.png'
        Image.new('RGB',(100,100),'#826749').save(self.original)
        s.remember(self.library,'Dexy',[self.original.name])
        shutil.copyfile(self.original,self.p/'Media'/self.original.name)
        s.remember(self.p,'Dexy',[self.original.name])
        self.calls=[];self.visual_calls=[];self.clip_reviews=[];self.image_reviews=[];self.plan_calls=0;self.dialogues=['',''];self.voice_calls=[];self.voice_results=[];self.locations=['Hallway','Hallway'];self.story_times=['Night one','Night one']
        self.payload=dict(brief='Produce a one-minute supernatural movie starring Dexy.',duration=60,resolution='480p',ratio='16:9',retakes=1,continuity='all',budget=45.0,confirm=True,prepare_publisher=True)
    def create(self,**kw):
        with patch.object(self.af,'start'):
            return self.af.begin(self.p,dict(self.payload,**kw))
    def visual_fixture(self,data,obj):
        candidates=data.get('reference_candidates',[])
        if candidates:
            matched=next(a for a in obj['assets'] if a['name']=='Dexy')
            for a in obj['assets']:a['reference_views']=[]
            matched['reference_views']=[{'id':x['id'],'role':'body' if len(candidates)>1 and ('body' in x['file'].lower() or 'buddy' in x['file'].lower()) else 'face'} for x in candidates]
            matched['reference_reason']='Fixture script explicitly supplies these photos for Dexy.'
            obj['unassigned_references']=[]
        return obj
    def request(self,req,key,timeout):
        system=req['messages'][0]['content'];data=json.loads(req['messages'][1]['content'][0]['text'])
        self.plan_calls+=1
        if 'VISUAL CAST ASSIGNMENT AUDIT' in system:return json.dumps({'pass':True,'reason':'Fixture assignment consistent with prompt'})
        if 'FULL SCRIPT CAST INDEX ONLY' in system:
            return json.dumps(self.visual_fixture(data,{'assets':[dict(name='Dexy',kind='character',appearance='Dark complexion, original face, cream shirt',catalogue_id=next((x['id'] for x in data['catalogue'] if x['alias']=='Dexy'),None),requires_original=True)]}))
        if 'full story with beginning' in system:
            return json.dumps(self.visual_fixture(data,dict(title='The Lost Key',logline='A key reveals a secret.',story='Dexy finds a mysterious key and opens the locked door.',visual_style='cinematic naturalistic',beats=['Find the key','Open the door']+['Continue through the door']*(len(data['clip_durations'])-2),assets=[dict(name='Dexy',kind='character',appearance='Dark complexion, original face, cream shirt',catalogue_id=next((x['id'] for x in data['catalogue'] if x['alias']=='Dexy'),None),requires_original=True)],description='A mystery',tags=['film'])))
        if 'FULL SCRIPT METADATA ONLY' in system:
            return json.dumps({'scenes':[dict(number=x['number'],title='AI rewritten title',cast_assets=['A1'],speakers=[],dialogue='',prompt='UNAUTHORISED REWRITTEN SCENE',ending='Dexy looks at the door',location='Hallway',story_time='Night one',ending_location='Hallway',ending_story_time='Night one',transition_reason='Direct continuation',continuation=x['number']>1,opening_mode='extend' if x['number']>1 else 'new_scene') for x in data['clips']]})
        if 'corrected JSON scenes' in system:return json.dumps(data['draft'])
        if 'exactly one for every requested' in system:
            return json.dumps({'scenes':[dict(number=x['number'],title=x['beat'],cast_assets=['A1'],speakers=['A1'] if self.dialogues[x['number']-1] else [],dialogue=self.dialogues[x['number']-1],prompt='Dexy cautiously walks through the hallway holding the old key, looking into the shadows. Cinematic realistic action.',ending='Dexy looks at the door',location=self.locations[x['number']-1],story_time=self.story_times[x['number']-1],ending_location=self.locations[x['number']-1],ending_story_time=self.story_times[x['number']-1],transition_reason='Direct continuation',continuation=x['number']>1) for x in data['requested_clips']]})
        if 'Examine only supplied stills' in system:return json.dumps(self.image_reviews.pop(0) if self.image_reviews else dict(pass_=True,score=95,reason='Consistent reference').__or__({'pass':True}))
        if 'strict visual continuity supervisor' in system:return json.dumps(self.clip_reviews.pop(0) if self.clip_reviews else {'pass':True,'score':92,'reason':'Visible identity consistent'})
        raise AssertionError(system)
    def image(self,p,item,key):
        self.calls.append(('image',tuple(item['references'])))
        f=s.e.unique(p/'Media','Sheet','.png')
        Image.new('RGB',(100,100),'#826749').save(f);return f.name
    def submit(self,key,model,prompt,seconds,res,ratio,refs,mode,audio_refs,receipt,video_refs=()):
        self.calls.append(('video',None,[x.name for x in refs],prompt,[x.name for x in audio_refs]));self.visual_calls.append([x.name for x in video_refs]);return 'task-'+str(len(self.calls))
    def extend(self,key,path,prompt,seconds,res,direction,context,refs,voices,generate_audio,receipt,model="seedance-2.5"):
        self.calls.append(('video',path.name,[x.name for x in refs],prompt,[x.name for x in voices]));return 'task-'+str(len(self.calls))
    def info(self,path):
        return {'duration':60 if 'AutoFilm ' in path.name or '.autofilm-' in path.name else 30,'fps':25,'audio':True}
    def voice_analysis(self,p,source,aliases,history,key,**kwargs):
        self.voice_calls.append((source.name,list(aliases),kwargs))
        if self.voice_results:return self.voice_results.pop(0),30
        return [{'alias':name,'start':2+i*4,'end':5+i*4,'confirmed':True,'reason':'Clear spoken line corresponding to character dialogue'} for i,name in enumerate(aliases)],30
    def voice_extract(self,source,start,end,out,clean=False):
        with wave.open(str(out),'wb') as f:
            f.setnchannels(1);f.setsampwidth(2);f.setframerate(24000)
            data=array('h',(int(3000*math.sin(2*math.pi*220*i/24000)) for i in range(round(24000*(end-start)))))
            f.writeframes(data.tobytes())
        return out
    def execute(self,**overrides):
        j=self.af.read(self.p)
        def download(key,tid,out):out.write_bytes(b'fake valid video');return out
        def join(paths,out):out.write_bytes(b'fake joined video');return out
        def sample(path,count,td):return [(7,self.original),(15,self.original)]
        def frame(path,t,out):shutil.copyfile(self.original,out);return t
        defaults=dict(director_request=self.request,director_image=self.image,identify_voice_segments=self.voice_analysis)
        eng=dict(submit=self.submit,submit_extension=self.extend,status=lambda *a:{'status':'done'},download=download,copy_join=join,info=self.info,probe=lambda *a:[{'codec_type':'video','width':854,'height':480}],samples=sample,frame=frame,extract_voice=self.voice_extract,ff=lambda *a,**kw:None)
        eng.update(overrides)
        with ExitStack() as stack:
            for name,fn in defaults.items():stack.enter_context(patch.object(s,name,side_effect=fn))
            for name,fn in eng.items():stack.enter_context(patch.object(s.e,name,side_effect=fn))
            stack.enter_context(patch.object(s.PUBLISHER,'register_finished',return_value=j['id']))
            s.ACTIVE[self.p.name]=j['id'];self.af.worker(self.p,j['id'])
        return self.af.read(self.p)
    def test_director_handoff_preserves_numbering_and_uses_selected_ending(self):
        prior=self.p/'Media'/'Clip 23.mp4';prior.write_bytes(b'original')
        script='DEXY: Use the supplied Dexy photo.\nCLIP 24 [EXTEND] — 30 seconds\nDexy continues directly from the preceding clip.\nCLIP 25 [NEW] — 30 seconds\nDexy enters a different room.'
        self.create(brief=script,input_mode='full_script',continue_project=True,continuation_source=prior.name)
        j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertEqual(j['clip_start'],24)
        videos=[v for v in self.calls if v[0]=='video'];self.assertEqual(len(videos),2)
        self.assertEqual(videos[0][1],prior.name);self.assertIsNone(videos[1][1])
        self.assertIn('EXTEND CLIP 23',videos[0][3])
        self.assertEqual([r['takes'][0]['record']['clip_number'] for r in j['scenes']],[24,25])
        self.assertEqual(prior.read_bytes(),b'original')
        self.assertNotIn('publisher_id',j)
    def test_no_paid_retake_until_draft_done(self):
        j=self.create()
        j['state']='paused';self.af.save(self.p,j,False)
        for action in ('retry-quality','retry-draft-clip'):
            with self.assertRaisesRegex(ValueError,'first pass|draft to finish'):
                self.af.action(self.p,action,{'id':j['id'],'number':1,'confirm':True})
        self.assertEqual(self.calls,[])
    def test_select_previous_saved_take_without_generation(self):
        self.clip_reviews=[{'pass':False,'score':70,'reason':'Slight continuity problem'}]
        self.create();j=self.execute()
        old=j['scenes'][0]['selected_task']
        with patch.object(self.af,'start'):j=self.af.action(self.p,'retry-draft-clip',{'id':j['id'],'number':1,'confirm':True})
        j=self.execute();self.assertEqual(j['state'],'done',j.get('error'))
        new_movie=j['movie'];count=len([v for v in self.calls if v[0]=='video'])
        self.assertEqual(count,3)
        with patch.object(self.af,'start'):j=self.af.action(self.p,'select-draft-take',{'id':j['id'],'number':1,'task_id':old,'confirm':True})
        j=self.execute();self.assertEqual(j['state'],'done',j.get('error'))
        self.assertEqual(len([v for v in self.calls if v[0]=='video']),count)
        self.assertEqual(j['scenes'][0]['selected_task'],old)
        self.assertTrue(s.target(self.p,new_movie).exists())
    def test_full_script_exact_sections_timing_and_routing(self):
        shared='Dexy wears the original charcoal coat. No earrings. Exactly fifty people in the crowd.'
        first='CLIP 1 [NEW] — 30 seconds\nDexy stands in the hallway holding a stone; hold the exact composition. Keep his left hand still.'
        second='CLIP 2 [EXTEND] — 30 seconds\nDexy continues from the exact previous shot, then lowers the stone; do not insert any additional dialogue.'
        script=shared+'\n\n'+first+'\n\n'+second+'\n\nFINAL ASSEMBLY: Join the clips in order.'
        self.create(brief=script,input_mode='full_script',default_clip_seconds=15,duration=15)
        j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertEqual(j['brief'],script)
        self.assertEqual(j['durations'],[30,30])
        self.assertEqual(j['script_sections'][0]['text'],first);self.assertEqual(j['script_sections'][1]['text'],second)
        self.assertEqual([r['prompt'] for r in j['scenes']],[first,second])
        videos=[v for v in self.calls if v[0]=='video']
        self.assertEqual(len(videos),2)
        for v,original in zip(videos,[first,second]):
            self.assertIn(shared,v[3]);self.assertIn(original,v[3]);self.assertNotIn('UNAUTHORISED REWRITTEN SCENE',v[3])
            self.assertNotIn('AI rewritten title',v[3])
        self.assertEqual(videos[1][1],j['scenes'][0]['file'])
        self.assertEqual(j['script_assembly'],'FINAL ASSEMBLY: Join the clips in order.')
        self.assertEqual(self.plan_calls,4) # outline, one reference review, two video reviews; explicit routing needs no AI metadata
    def test_full_script_outline_accepts_asset_only_and_retries_invalid_cast(self):
        script='TITLE: WHO WANTS THE STONE?\nDEXY: Only the uploaded original.\nTHE CROWD: 50 anonymous extras.\nCLIP 1 — The mob\nDuration: 20 seconds\nGeneration method: NEW GENERATION\nDexy intervenes between the crowd and frightened accused man.\nCLIP 2 — The stone\nDuration: 20 seconds\nGeneration method: NATIVE VIDEO EXTENSION OF CLIP 1\nDexy receives the stone and holds it out to the crowd.'
        j=self.create(brief=script,input_mode='full_script')
        # Legacy journal still has no parsed method directives.
        for r in j['script_sections']:r['route']=None
        j['state']='paused';j['text_calls']=3;j['error']='AI returned incomplete or oversized production text.'
        self.af.save(self.p,j,False)
        with patch.object(self.af,'start'):j=self.af.action(self.p,'resume',{'id':j['id']})
        requests=[]
        def request(req,key,timeout):
            data=json.loads(req['messages'][1]['content'][0]['text']);requests.append(data)
            self.assertIn('FULL SCRIPT CAST INDEX ONLY',req['messages'][0]['content'])
            original=next(x['id'] for x in data['catalogue'] if x['alias']=='Dexy')
            assets=[dict(name='Dexy',kind='character',appearance='Exact supplied face',catalogue_id=original,requires_original=True),dict(name='THE CROWD',kind='character',appearance='50 diverse anonymous extras',catalogue_id=None,requires_original=True)]
            if len(requests)==1:assets[0]['appearance']=''
            else:self.assertIn('Cast appearance for Dexy',data['validation_error'])
            return json.dumps(self.visual_fixture(data,{'assets':assets}))
        with patch.object(s,'director_request',side_effect=request):self.af.make_outline(self.p,j)
        self.assertEqual(j['phase'],'scripts')
        self.assertEqual(j['title'],'WHO WANTS THE STONE?')
        self.assertEqual(j['brief'],script)
        self.assertEqual(j['durations'],[20,20])
        self.assertEqual([x['route'] for x in j['script_sections']],['new_scene','extend'])
        crowd=j['assets'][1]
        self.assertTrue(af.anonymous_group(crowd));self.assertFalse(crowd['requires_original']);self.assertIsNone(crowd['source'])
        self.assertEqual(j['text_calls'],5);self.assertEqual(j['spent_estimate'],0);self.assertEqual(self.calls,[])

    def test_full_script_autocorrects_speaker_ids_and_crowd_without_pausing(self):
        script='TITLE: WHO WANTS THE STONE?\nDEXY: Use only the uploaded original.\nCLIP 1 [NEW] — 30 seconds\nDexy intervenes as the crowd chants.\nDEXY (firmly): "Leave him alone!"\nTHE ACCUSED MAN: "I stole the money."\nCROWD: "Thief!"\nCLIP 2 — 30 seconds\nDexy holds the stone silently.'
        j=self.create(brief=script,input_mode='full_script')
        def outline(req,key,timeout):
            data=json.loads(req['messages'][1]['content'][0]['text'])
            return json.dumps(self.visual_fixture(data,{'assets':[dict(name=n,kind='character',appearance='Distinct contemporary wardrobe and appearance',requires_original=n=='Dexy') for n in ('Dexy','THE ACCUSED MAN','THE CROWD')]}))
        with patch.object(s,'director_request',side_effect=outline):self.af.make_outline(self.p,j)
        seen=[]
        def metadata(req,key,timeout):
            seen.append(req)
            return json.dumps({'scenes':[dict(number=x['number'],cast_assets=['A1','A3','A3'] if x['number']==1 else ['A1'],speakers=['Dexy','A3','A999','A3'] if x['number']==1 else ['A1'],dialogue='Crowd: Thief!\nDexy: Leave him alone!\nAccused: I stole the money.' if x['number']==1 else '',ending='Dexy looks at the crowd',location='Street',story_time='Present',ending_location='Street',ending_story_time='Present',transition_reason='Direct continuation',continuation=x['number']>1,opening_mode='extend' if x['number']>1 else 'new_scene') for x in j['script_sections']]})
        with patch.object(s,'director_request',side_effect=metadata):self.af.index_full_script(self.p,j)
        self.assertEqual(len(seen),1)
        self.assertEqual(j['phase'],'references')
        r=j['scenes'][0]
        self.assertEqual(r['speakers'],['A1','A2'])
        self.assertNotIn('A3',r['speakers']);self.assertIn('A2',r['cast_assets'])
        self.assertEqual(j['scenes'][1]['speakers'],[])
        self.assertEqual(r['prompt'],j['script_sections'][0]['text'])
        self.assertNotIn('speaker_review',r);self.assertEqual(j['spent_estimate'],0)
        self.assertEqual(self.af.speaker_ids(j,r),['A1','A2'])
    def test_unresolved_speaker_is_review_flag_not_production_block(self):
        j=self.create()
        j['assets']=[dict(id='A1',name='Dexy',kind='character'),dict(id='A2',name='Nicole',kind='character'),dict(id='A3',name='THE CROWD',kind='character')]
        meta=self.af.normalize_speaker_metadata(j,'Unknown person: Stop!\nCrowd: Thief!',['A1','A3'],['A1','A2','A3'])
        row=dict(meta,number=1,cast_assets=['A1','A2','A3'],dialogue='Unknown person: Stop!\nCrowd: Thief!',title='Mob',state='pending')
        self.assertEqual(self.af.speaker_ids(j,row),[])
        self.assertIn('Review speaker attribution',row['speaker_review'])
        j['scenes']=[row]
        self.assertEqual(len(af.review_items(j)),1)
        crowd=self.af.normalize_speaker_metadata(j,'The crowd: Thief!', ['A3'], ['A3'])
        self.assertEqual(crowd['speakers'],[])
        self.assertNotIn('speaker_review',crowd)

    def test_saved_metadata_failure_resumes_direct_without_more_planning_calls(self):
        script='TITLE: The stone\nDEXY: Only the uploaded original.\nCLIP 1 [NEW] — 30 seconds\nDexy walks along the street.\nCLIP 2 [EXTEND] — 30 seconds\nDexy stops beside the door.'
        j=self.create(brief=script,input_mode='full_script')
        with patch.object(s,'director_request',side_effect=self.request):self.af.make_outline(self.p,j)
        j.update(state='paused',error='Full Script metadata needs attention: Missing clip metadata. Original script preserved; no video submitted.',text_calls=10)
        self.af.save(self.p,j,False)
        with patch.object(self.af,'start'):j=self.af.action(self.p,'resume',{'id':j['id']})
        self.assertTrue(j['script_metadata_disabled'])
        # No optional metadata request. Continue through reference preparation,
        # exact Seedance prompts, and native extension after accepted first clip.
        j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertEqual(self.plan_calls,4) # outline + subsequent image/clip reviews, no scene metadata
        videos=[v for v in self.calls if v[0]=='video']
        self.assertEqual(len(videos),2);self.assertEqual(videos[1][1],j['scenes'][0]['file'])
        self.assertEqual(j['durations'],[30,30])
        for v,r in zip(videos,j['script_sections']):self.assertIn(r['text'],v[3])
    def test_optional_visual_review_outage_does_not_buy_retakes_or_stop_full_script(self):
        script='TITLE: The stone\nDEXY: Only the uploaded original.\nCLIP 1 [NEW] — 30 seconds\nDexy walks along the street.\nCLIP 2 [EXTEND] — 30 seconds\nDexy stops beside the door.'
        self.create(brief=script,input_mode='full_script')
        # Simulate both reference and video review returning malformed JSON.
        original_request=self.request
        def broken(req,key,timeout):
            system=req['messages'][0]['content']
            if 'Examine only supplied stills' in system or 'strict visual continuity supervisor' in system:
                return '{}'
            return original_request(req,key,timeout)
        self.request=broken
        j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertTrue(j['review_required'])
        videos=[v for v in self.calls if v[0]=='video']
        self.assertEqual(len(videos),2)
        self.assertEqual(videos[1][1],j['scenes'][0]['file'])
        self.assertEqual(j['assets'][0]['originals'],[self.original.name])
        self.assertFalse(j['assets'][0]['use_sheet'])
        self.assertTrue(all(x['state']=='provisional' for x in j['scenes']))
        self.assertTrue(all(len(x['takes'])==1 for x in j['scenes']))
    def test_bad_optional_metadata_does_not_block_or_repeat(self):
        script='TITLE: The stone\nDEXY: Only the uploaded original.\nCLIP 1 — 30 seconds\nDexy looks at a door.\nCLIP 2 — 30 seconds\nDexy continues directly from the previous clip.'
        j=self.create(brief=script,input_mode='full_script')
        with patch.object(s,'director_request',side_effect=self.request):self.af.make_outline(self.p,j)
        with patch.object(s,'director_request',return_value='{}') as request:
            self.af.index_full_script(self.p,j)
        self.assertEqual(request.call_count,1)
        self.assertEqual(j['phase'],'references')
        self.assertTrue(j['script_metadata_disabled'])
        self.assertEqual(j['scenes'][1]['resolved_route'],'extend')
        self.assertEqual([x['prompt'] for x in j['scenes']],[x['text'] for x in j['script_sections']])
        self.assertEqual(j['spent_estimate'],0)
    def test_same_scene_chain_resets_with_boundary_without_retake(self):
        self.create(duration=120,budget=100.0)
        self.locations=['Hallway']*4;self.story_times=['Night one']*4;self.dialogues=['']*4
        def extract(path,out):
            shutil.copyfile(self.original,out);return 'last'
        j=self.execute(last_usable_frame=extract,info=lambda path:{'duration':120 if 'AutoFilm ' in path.name or '.autofilm-' in path.name else 30,'fps':25,'audio':True})
        self.assertEqual(j['state'],'done',j.get('error'))
        vids=[v for v in self.calls if v[0]=='video']
        self.assertEqual(len(vids),4)
        self.assertEqual([bool(v[1]) for v in vids],[False,True,True,False])
        self.assertTrue(all(len(r['takes'])==1 for r in j['scenes']))
        for i in range(1,4):
            self.assertIn('Dexy Original.png',vids[i][2])
            self.assertTrue(any(n.startswith('reference_boundary_') for n in vids[i][2]))
            self.assertEqual(j['scenes'][i]['takes'][0]['record']['boundary_reference']['source_file'],j['scenes'][i-1]['file'])
        self.assertIn('QUALITY RESET',vids[3][3])

    def test_flashback_return_references_accepted_earlier_clip_without_extension(self):
        self.create(duration=90,budget=60.0,retakes=0)
        self.locations=['Street','Office','Street'];self.story_times=['Present','Past','Present'];self.dialogues=['','','']
        def info(path):
            if '_continuity_' in path.name:return {'duration':6,'fps':25,'audio':False}
            return {'duration':90 if 'AutoFilm ' in path.name or '.autofilm-' in path.name else 30,'fps':25,'audio':True}
        def ff(args,*other,**kw):
            if '_continuity_' in str(args[-1]):Path(args[-1]).write_bytes(b'silent excerpt')
        j=self.execute(info=info,ff=ff)
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertEqual([r['actual_route'] for r in j['scenes']],['new_scene','new_scene','reference'])
        self.assertEqual(self.visual_calls[:2],[[],[]])
        self.assertEqual(len(self.visual_calls[2]),1)
        record=j['scenes'][2]['takes'][0]['record']
        self.assertEqual(record['continuity_reference']['source_file'],j['scenes'][0]['file'])
        self.assertEqual(record['production']['visual_sources'],[j['scenes'][0]['file']])
        self.assertEqual(record['kind'],'generation')
        self.assertLessEqual(j['spent_estimate'],j['budget'])
        self.assertIn('VISUAL CONTINUITY ONLY',record['prompt'])

    def test_full_script_duration_and_number_validation(self):
        a='CLIP 1 [NEW] — 12 seconds\nDexy walks into the hall and pauses beside the door.'
        b='CLIP 2 [NEW]\nDuration: 8 seconds\nA deliberate hard cut to Dexy sitting in the office.'
        settings=self.af.settings(dict(self.payload,brief=a+'\n'+b,input_mode='full_script',default_clip_seconds=30))
        self.assertEqual(settings['durations'],[12,8]);self.assertEqual(settings['duration'],20)
        for invalid in [a+'\n'+b.replace('CLIP 2','CLIP 3'),a.replace('12 seconds','35 seconds'),a.replace('[NEW]','[EXTEND]'),'Do a movie with no numbered clip headings.']:
            with self.assertRaises(ValueError):self.af.settings(dict(self.payload,brief=invalid,input_mode='full_script'))
        self.assertEqual(self.calls,[])
    def test_full_script_default_duration_only_when_unspecified(self):
        source='CLIP 1 [NEW]\nDexy stands near the door, holding a stone firmly in one hand.'
        plan=self.af.settings(dict(self.payload,brief=source,input_mode='full_script',default_clip_seconds=17))
        self.assertEqual(plan['durations'],[17]);self.assertEqual(plan['script_sections'][0]['text'],source)
    def test_legacy_paused_four_clip_draft_is_repaired_in_small_batches(self):
        j=self.create(duration=120,budget=60.0)
        # Reproduce an existing journal after outline, draft and failed critique.
        j.update(phase='scripts',state='paused',text_calls=3,title='Who wants the stone?',story='A crowd learns mercy.',visual_style='Cinematic realism',beats=['Accusation','Memory','Truth','Mercy'])
        j['assets']=[{'id':'A1','name':'Dexy','kind':'character','appearance':'Exact original face','source':None,'originals':[],'sheet':None,'voices':[]}]
        draft=[dict(number=n,title='Clip '+str(n),cast_assets=['A1'],speakers=[],dialogue='',prompt='Dexy looks around the multicultural crowd and calmly extends the stone, realistic cinematic acting.',ending='Dexy looks at the crowd',location='Shopping street',story_time='Afternoon',transition_reason='Direct continuation',continuation=n>1) for n in range(1,5)]
        j['scene_draft']={'scenes':draft};j['error']='AI returned incomplete or oversized production text.';self.af.save(self.p,j,False)
        with patch.object(self.af,'start'):j=self.af.action(self.p,'resume',{'id':j['id']})
        requests=[]
        def request(req,key,timeout):
            payload=json.loads(req['messages'][1]['content'][0]['text']);requests.append(payload)
            result=json.loads(json.dumps(payload['draft']))
            for row in result['scenes']:row.update(ending_location=row['location'],ending_story_time=row['story_time'])
            if len(requests)==1:result['scenes'][0].pop('location')
            if len(requests)==2:self.assertIn('Clip 1 location',payload['validation_error'])
            return json.dumps(result)
        with patch.object(s,'director_request',side_effect=request):
            self.af.write_scenes(self.p,j)
            self.assertEqual([r['number'] for r in j['scenes']],[1,2]);self.assertEqual([r['number'] for r in j['scene_draft']['scenes']],[3,4])
            self.af.write_scenes(self.p,j)
        self.assertEqual([r['number'] for r in j['scenes']],[1,2,3,4]);self.assertEqual(j['phase'],'references')
        self.assertEqual([len(x['requested_clips']) for x in requests],[2,2,2]);self.assertNotIn('scene_draft',j)
        self.assertEqual(j['spent_estimate'],0);self.assertEqual(j['text_calls'],6)
        self.assertEqual(self.calls,[])

    def test_persistent_malformed_critic_is_bounded_and_actionable(self):
        j=self.create()
        with patch.object(s,'director_request',side_effect=self.request):self.af.make_outline(self.p,j)
        def request(req,key,timeout):
            if 'corrected JSON scenes' in req['messages'][0]['content']:
                data=json.loads(req['messages'][1]['content'][0]['text']);result=data['draft'];result['scenes'][0]['prompt']='x'*7000;return json.dumps(result)
            return self.request(req,key,timeout)
        with patch.object(s,'director_request',side_effect=request):
            with self.assertRaisesRegex(ValueError,'Clip 1 prompt.*7000 characters'):self.af.write_scenes(self.p,j)
        self.assertEqual(j['text_calls'],4);self.assertEqual(j['spent_estimate'],0);self.assertEqual(j['scenes'],[]);self.assertIn('scene_draft',j)

    def test_multicultural_scene_can_keep_eight_named_references(self):
        j=self.create();j.update(visual_style='Photorealistic',assets=[{'id':'A'+str(n),'name':'Actor'+str(n),'kind':'character','source':None,'appearance':'Distinctive wardrobe'} for n in range(1,9)])
        row=dict(number=1,title='Crowd',cast_assets=[a['id'] for a in j['assets']],speakers=[],dialogue='',prompt='Eight distinct actors form a quiet crowd around the central character, with all identities clearly preserved.',ending='Crowd stands still',location='City street',story_time='Afternoon',ending_location='City street',ending_story_time='Afternoon',transition_reason='Opening shot',continuation=False)
        result=self.af.validate_scenes(j,{'scenes':[row]},0,1,None)
        self.assertEqual(len(result[0]['cast_assets']),8)

    def test_flashbacks_inside_clip_do_not_break_native_extension(self):
        j=self.create();j.update(visual_style='Cinematic realism',assets=[{'id':'A1','name':'Dexy','kind':'character','source':None,'appearance':'Exact original face'},{'id':'A2','name':'Street','kind':'location','source':None,'appearance':'Modern street'},{'id':'A3','name':'Office','kind':'location','source':None,'appearance':'Earlier office'}])
        row=dict(number=1,title='Accusation',cast_assets=['A1','A2'],speakers=[],dialogue='',prompt='Dexy calmly holds the stone out to the crowd in the street, then waits for their response.',ending='Dexy extends his hand.',location='Street',story_time='Present',ending_location='Street',ending_story_time='Present',transition_reason='Opening',continuation=False)
        second=dict(row,number=2,title='Memory',cast_assets=['A1','A2','A3'],prompt='Continue on Dexy in the street, cut to an earlier office flashback, then return to the exact present-day street and extended hand.',continuation=True,transition_reason='Same opening, includes flashback')
        result=self.af.validate_scenes(j,{'scenes':[row,second]},0,2,None)
        self.assertTrue(result[1]['continuation']);self.assertIn('Native extension',result[1]['transition_reason'])
        row.update(ending_location='Office',ending_story_time='Past')
        result=self.af.validate_scenes(j,{'scenes':[row,second]},0,2,None)
        self.assertFalse(result[1]['continuation'])

    def test_existing_paused_film_override_and_rejected_reference_reconciliation(self):
        j=self.create(duration=120,budget=60.0);j.update(phase='references',state='uncertain',images_done=2,spent_estimate=.045,error='API returned HTTP 400. Check credentials, balance, model access and provider dashboard.',inflight={'kind':'image','at':1})
        j['scenes']=[{'number':n,'continuation':False,'transition_reason':'Fresh generation','location':'Street','story_time':'Present','ending_location':'Street','ending_story_time':'Present','state':'pending','takes':[]} for n in range(1,5)]
        j['assets']=[{'name':'Dexy','sheet':'Saved1.png'},{'name':'Other actor','sheet':'Saved2.png'}];self.af.save(self.p,j,False)
        with self.assertRaises(ValueError):self.af.action(self.p,'extend-continuous-film',{'id':j['id']})
        j=self.af.action(self.p,'extend-continuous-film',{'id':j['id'],'confirm':True})
        self.assertEqual([r['continuation'] for r in j['scenes']],[False,True,True,True]);self.assertEqual(j['state'],'uncertain');self.assertEqual(j['images_done'],2);self.assertEqual(j['spent_estimate'],.045)
        self.assertEqual(j['inflight']['kind'],'image')
        with self.assertRaises(ValueError):self.af.action(self.p,'reconcile-rejected-reference',{'id':j['id']})
        j=self.af.action(self.p,'reconcile-rejected-reference',{'id':j['id'],'confirm':True});self.assertEqual(j['state'],'paused');self.assertIsNone(j['inflight']);self.assertEqual(j['spent_estimate'],.045);self.assertEqual(j['images_done'],2);self.assertEqual(self.calls,[])
        j.update(state='uncertain',inflight={'kind':'image'},error='Unconfirmed provider call');self.af.save(self.p,j,False)
        with self.assertRaises(ValueError):self.af.action(self.p,'reconcile-rejected-reference',{'id':j['id'],'confirm':True})

    def test_explicit_new_dexy_face_overrides_old_named_catalogue(self):
        new=self.p/'Media'/'Phone portrait.jpg'
        Image.new('RGB',(100,100),'#505050').save(new)
        j=self.create(references=[new.name]);j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertEqual(self.calls[0],('image',(new.name,)))
        self.assertTrue(all(new.name in c[2] and self.original.name not in c[2] for c in self.calls if c[0]=='video'))
        self.assertEqual(s.memory(self.library)['Dexy'],[self.original.name])

    def test_only_project_image_is_used_even_without_checkbox(self):
        (self.p/'Media'/self.original.name).unlink()
        new=self.p/'Media'/'Phone portrait.jpg'
        Image.new('RGB',(100,100),'#505050').save(new)
        j=self.create()
        self.assertTrue(all(r['project']==self.p.name for r in j['catalog']))
        j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertEqual(self.calls[0],('image',(new.name,)))

    def test_two_views_one_dexy_identity_never_read_library(self):
        face=self.p/'Media'/'Phone Face.jpg';body=self.p/'Media'/'Body full.jpg'
        Image.new('RGB',(100,100),'#505050').save(face)
        Image.new('RGB',(100,100),'#606060').save(body)
        script='TITLE: WHO WANTS THE STONE?\nDEXY: Use exclusively the facial reference image uploaded to this project.\nCLIP 1 [NEW] — 30 seconds\nDexy stands in the hallway holding a stone.\nCLIP 2 [EXTEND] — 30 seconds\nDexy continues holding the stone.'
        j=self.create(brief=script,input_mode='full_script',references=[body.name,face.name])
        self.assertEqual(len(j['catalog']),1);self.assertEqual(j['dexy_reference_set']['files'],[face.name,body.name])
        self.assertTrue(all(x['project']==self.p.name for x in j['catalog']))
        j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertEqual(self.calls[0],('image',(face.name,body.name)))
        for v in [x for x in self.calls if x[0]=='video']:
            self.assertIn(face.name,v[2]);self.assertIn(body.name,v[2]);self.assertNotIn(self.original.name,v[2])
            self.assertIn('Dexy master FACE',v[3]);self.assertIn('Dexy master BODY',v[3])
    def test_multimodal_casting_two_actors_generic_filenames(self):
        names=['IMG_6047.png','IMG_8901.png','IMG_7734.png','IMG_2291.png']
        for i,n in enumerate(names):
            Image.new('RGB',(140,70) if i%2==0 else (70,180),(20*i,80,40)).save(self.p/'Media'/n)
        script='TITLE: The meeting\nFirst and second attachments belong to Mira: her face and her body respectively. Third and fourth belong to Daniel: his face and his body. Create a fictional cashier.\nCLIP 1 [NEW] — 20 seconds\nMira and Daniel buy a coffee from the cashier.'
        j=self.create(brief=script,input_mode='full_script',references=names)
        seen=[]
        def request(req,key,timeout):
            parts=req['messages'][1]['content'];data=json.loads(parts[0]['text']);system=req['messages'][0]['content']
            self.assertEqual(len([x for x in parts if x['type']=='image_url']),4)
            self.assertEqual([x['file'] for x in data['reference_candidates']],names)
            self.assertTrue(all(x['image_url']['url'].startswith('data:image/jpeg;base64,') for x in parts if x['type']=='image_url'))
            seen.append(system)
            if 'VISUAL CAST ASSIGNMENT AUDIT' in system:return json.dumps({'pass':True,'reason':'The script explicitly maps each pair.'})
            return json.dumps({'assets':[dict(name=name,kind='character',appearance='Contemporary street wardrobe',requires_original=bool(ids),reference_views=[dict(id=id,role=role) for id,role in ids],reference_reason='Explicit attachment order and framing' if ids else '') for name,ids in [('Mira',[('P1','face'),('P2','body')]),('Daniel',[('P3','face'),('P4','body')]),('Cashier',[])]],'unassigned_references':[]})
        with patch.object(s,'director_request',side_effect=request):self.af.make_outline(self.p,j)
        self.assertEqual(len(seen),2);self.assertEqual(j['phase'],'scripts')
        self.assertEqual([x['source']['files'] if x['source'] else None for x in j['assets']],[names[:2],names[2:],None])
        self.assertEqual(j['assets'][1]['source']['reference_roles'],{names[2]:'face',names[3]:'body'})
        self.assertNotIn(self.original.name,str(j['visual_casting']))
        self.assertEqual(self.calls,[]);self.assertEqual(j['spent_estimate'],0)
        # Ensure the per-character mappings reach actual reference generation and video prompts.
        for asset in j['assets'][:2]:
            with patch.object(s,'director_image',side_effect=self.image):self.af.reference(self.p,j,asset)
            asset['use_sheet']=True
        _,_,mapping,_,_=self.af.render_refs(self.p,j,{'seconds':20,'cast_assets':['A1','A2'],'speakers':[],'dialogue':''})
        self.assertIn('Mira master FACE: @Image1',str(mapping));self.assertIn('Daniel master BODY: @Image5',str(mapping))

    def test_multimodal_cast_duplicate_and_ambiguous_are_rejected(self):
        names=['generic1.png','generic2.png']
        for n in names:Image.new('RGB',(100,100)).save(self.p/'Media'/n)
        j=self.create(references=names)
        candidates=self.af.casting_candidates(self.p,j)
        def asset(name,ids):return dict(name=name,kind='character',reference_views=[dict(id=x,role='face') for x in ids],reference_reason='Fixture')
        with self.assertRaisesRegex(ValueError,'multiply assigned'):
            self.af.resolve_visual_cast(self.p,j,{'assets':[asset('Mira',['P1']),asset('Daniel',['P1'])],'unassigned_references':[]},candidates)
        with self.assertRaisesRegex(ValueError,'assignment unclear'):
            self.af.resolve_visual_cast(self.p,j,{'assets':[asset('Mira',['P1'])],'unassigned_references':[{'id':'P2','status':'ambiguous','reason':'Contradictory assignment'}]},candidates)
        self.assertEqual(self.calls,[])

    def test_no_project_photo_does_not_fall_back_to_library(self):
        (self.p/'Media'/self.original.name).unlink()
        j=self.create();self.assertEqual(j['catalog'],[])
        j=self.execute()
        self.assertEqual(j['state'],'paused');self.assertIn('Original identity reference missing',j['error']);self.assertEqual(self.calls,[])
    def test_paused_operator_reply_groups_two_images_and_preserves_job(self):
        face=self.p/'Media'/'face.jpg';body=self.p/'Media'/'body.jpg'
        Image.new('RGB',(100,100)).save(face);Image.new('RGB',(100,100)).save(body)
        j=self.create(references=[body.name,face.name])
        j.update(state='paused',error='Multiple or ambiguous selected originals for DEXY.');self.af.save(self.p,j,False)
        j=self.af.action(self.p,'clarify',{'id':j['id'],'message':'Both images belong to Dexy, one for face and one for body. Do not use any other project.'})
        self.assertEqual(j['dexy_reference_set']['files'],[face.name,body.name]);self.assertEqual(j['clarifications'][0]['response_to'],'Multiple or ambiguous selected originals for DEXY.')
        self.assertEqual(j['spent_estimate'],0);self.assertEqual(j['state'],'paused')
        j=self.af.action(self.p,'select-project-originals',{'id':j['id'],'face':face.name,'body':body.name})
        self.assertEqual(j['catalog'][0]['files'],[face.name,body.name])
        self.assertEqual(self.calls,[])
        with patch.object(self.af,'start'):j=self.af.action(self.p,'resume',{'id':j['id']})
        j=self.execute();self.assertEqual(j['state'],'done',j.get('error'))

    def test_replace_cast_reference_preserves_history_and_budget(self):
        new=self.p/'Media'/'New face.jpg'
        j=self.create()
        with patch.object(s,'director_request',side_effect=self.request):self.af.make_outline(self.p,j);self.af.write_scenes(self.p,j)
        Image.new('RGB',(100,100),'#505050').save(new)
        a=j['assets'][0]
        with patch.object(s,'director_image',side_effect=self.image):self.af.reference(self.p,j,a)
        old_sheet=a['sheet'];old_spend=j['spent_estimate']
        j.update(state='paused');self.af.save(self.p,j,False)
        j=self.af.action(self.p,'replace-cast-reference',{'id':j['id'],'asset_id':a['id'],'file':new.name,'correction':'No earrings or ear studs in any shot.','confirm':True})
        a=j['assets'][0]
        self.assertEqual(a['originals'],[new.name]);self.assertEqual(a['voices'],[]);self.assertIsNone(a['sheet'])
        self.assertEqual(a['reference_history'][0]['sheet'],old_sheet);self.assertTrue(s.target(self.p,old_sheet).exists())
        self.assertEqual(j['spent_estimate'],old_spend);self.assertEqual(j['state'],'paused')
        captured=[]
        def image(p,item,key):
            captured.append(item)
            return self.image(p,item,key)
        with patch.object(s,'director_image',side_effect=image):self.af.reference(self.p,j,a)
        self.assertEqual(captured[0]['references'],[new.name])
        self.assertIn('No earrings or ear studs',captured[0]['prompt'])
        a['use_sheet']=True;a['review']={'pass':True,'score':95,'reason':'Correct'}
        imgs,_,mapping,*_=self.af.render_refs(self.p,j,j['scenes'][0],compact=True)
        self.assertIn(new.name,imgs);self.assertNotIn(old_sheet,imgs);self.assertNotIn(self.original.name,imgs)
        self.assertIn('No earrings or ear studs',' '.join(mapping))
        j['scenes'][0]['takes']=[{'task_id':'already-submitted'}];self.af.save(self.p,j,False)
        with self.assertRaisesRegex(ValueError,'before video submission'):
            self.af.action(self.p,'replace-cast-reference',{'id':j['id'],'asset_id':a['id'],'file':new.name,'correction':'No earrings','confirm':True})

    def test_earring_only_edit_preserves_accepted_sheet_and_does_not_render_old_image(self):
        j=self.create()
        with patch.object(s,'director_request',side_effect=self.request):self.af.make_outline(self.p,j);self.af.write_scenes(self.p,j)
        a=j['assets'][0]
        with patch.object(s,'director_image',side_effect=self.image):self.af.reference(self.p,j,a)
        a.update(use_sheet=True,review={'pass':True,'score':94,'reason':'Accepted'})
        previous=a['sheet'];j.update(state='paused');self.af.save(self.p,j,False)
        j=self.af.action(self.p,'correct-cast-appearance',{'id':j['id'],'asset_id':a['id'],'correction':'No earrings; preserve everything else.','confirm':True})
        a=j['assets'][0];self.assertEqual(a['sheet_edit_source'],previous);self.assertEqual(a['reference_history'][0]['sheet'],previous)
        captured=[]
        def image(p,item,key):
            captured.append(item)
            return self.image(p,item,key)
        with patch.object(s,'director_image',side_effect=image):self.af.reference(self.p,j,a)
        self.assertEqual(captured[0]['references'],[previous])
        self.assertIn('Change ONLY',captured[0]['prompt'])
        a['use_sheet']=True;a['review']={'pass':True,'score':95,'reason':'Correct'}
        imgs,_,mapping,*_=self.af.render_refs(self.p,j,j['scenes'][0])
        self.assertEqual(imgs,[a['sheet']]);self.assertIn('No earrings',' '.join(mapping))
        self.assertTrue(s.target(self.p,previous).exists())

    def _prepared_corrected_sheet(self):
        j=self.create()
        with patch.object(s,'director_request',side_effect=self.request):self.af.make_outline(self.p,j);self.af.write_scenes(self.p,j)
        a=j['assets'][0]
        with patch.object(s,'director_image',side_effect=self.image):self.af.reference(self.p,j,a)
        a.update(appearance_override='No earrings in the reference or any video frame.',sheet_attempts=2,use_sheet=False,review={'pass':False,'score':89,'reason':'Visible ear is bare, but both ears cannot be checked in all four panels. No video frames were supplied.'},reference_correction_failed=True)
        j.update(state='paused');self.af.save(self.p,j,False)
        return j,a

    def test_hidden_ear_is_not_a_visible_defect(self):
        j,a=self._prepared_corrected_sheet();prior_sheet=a['sheet'];spend=j['spent_estimate']
        self.af.queue_existing_reference_review(a)
        self.image_reviews=[{'pass':False,'score':89,'reason':'Visible ears bare; hidden ear cannot be inspected.','identity_consistent':True,'visible_conflict':False,'issue_type':'limited_view','limitations':'One ear hidden in profiles.'}]
        with patch.object(s,'director_request',side_effect=self.request):self.af.review_reference(self.p,j,a)
        self.assertTrue(a['use_sheet']);self.assertTrue(a['review']['pass']);self.assertEqual(a['sheet'],prior_sheet)
        self.assertEqual(j['spent_estimate'],spend);self.assertEqual(len([c for c in self.calls if c[0]=='image']),1)
        self.assertFalse(a.get('reference_correction_failed',False))

    def test_actual_visible_earring_not_waived_by_good_score(self):
        j,a=self._prepared_corrected_sheet();self.af.queue_existing_reference_review(a)
        self.image_reviews=[{'pass':True,'score':89,'reason':'A silver earring is visible on the left ear.','identity_consistent':True,'visible_conflict':True,'issue_type':'visible_defect'}]
        with patch.object(s,'director_request',side_effect=self.request):
            with self.assertRaisesRegex(ValueError,'silver earring'):self.af.review_reference(self.p,j,a)
        self.assertFalse(a['use_sheet']);self.assertTrue(a['reference_correction_failed'])
        with self.assertRaisesRegex(ValueError,'visible mismatch'):
            self.af.action(self.p,'accept-existing-reference',{'id':j['id'],'asset_id':a['id'],'sheet':a['sheet'],'confirm':True})
        self.assertEqual(len([c for c in self.calls if c[0]=='image']),1)

    def test_resume_rechecks_legacy_saved_sheet_without_image_generation(self):
        j,a=self._prepared_corrected_sheet();sheet=a['sheet'];spend=j['spent_estimate']
        with patch.object(self.af,'start'):j=self.af.action(self.p,'resume',{'id':j['id']})
        a=j['assets'][0];self.assertTrue(a['recheck_existing_sheet']);self.assertNotIn('review',a);self.assertEqual(a['sheet'],sheet);self.assertEqual(j['spent_estimate'],spend)
        self.assertEqual(a['reference_review_history'][0]['review']['score'],89)

    def test_manual_accept_existing_sheet_keeps_original_verdict_and_budget(self):
        j,a=self._prepared_corrected_sheet();sheet=a['sheet'];spend=j['spent_estimate']
        j=self.af.action(self.p,'accept-existing-reference',{'id':j['id'],'asset_id':a['id'],'sheet':sheet,'confirm':True})
        a=j['assets'][0];self.assertTrue(a['use_sheet']);self.assertFalse(a['review']['pass']);self.assertEqual(a['operator_reference_acceptance']['sheet'],sheet);self.assertEqual(j['spent_estimate'],spend)
        self.assertFalse(a.get('reference_correction_failed',False));self.assertEqual(len([c for c in self.calls if c[0]=='image']),1)

    def test_end_to_end_cast_and_actual_extension(self):
        self.create();j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertEqual(self.calls[0],('image',('Dexy Original.png',)))
        videos=[x for x in self.calls if x[0]=='video']
        self.assertEqual(videos[0][1],None)
        self.assertEqual(videos[1][1],j['scenes'][0]['file'])
        self.assertIn('Dexy Original.png',videos[0][2]);self.assertIn('Dexy Original.png',videos[1][2])
        self.assertIn('@Image1',videos[0][3])
        self.assertEqual(len(videos),2);self.assertEqual(j['publisher_id'],j['id'])
        self.assertEqual(j['text_calls'],6) # outline, script, critic, sheet review, 2 clip reviews
        self.assertEqual(self.original.read_bytes(),(self.p/'Media'/self.original.name).read_bytes())
        self.assertLessEqual(j['spent_estimate'],j['budget'])
    def test_location_change_overrules_director_extension(self):
        self.locations=['Hallway','Park'];self.create();j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        videos=[v for v in self.calls if v[0]=='video']
        self.assertEqual([v[1] for v in videos],[None,None])
        self.assertFalse(j['scenes'][1]['continuation'])
        self.assertEqual(j['scenes'][1]['location'],'Park')
    def test_time_jump_overrules_director_extension(self):
        self.story_times=['Night one','Following morning'];self.create();j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertEqual([v[1] for v in self.calls if v[0]=='video'],[None,None])
        self.assertFalse(j['scenes'][1]['continuation'])
    def test_explicit_new_scene_overrides_same_setting_and_uses_locked_face(self):
        self.create(brief=self.payload['brief']+'\nCLIP 2: NEW SCENE')
        j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        videos=[v for v in self.calls if v[0]=='video']
        self.assertEqual([v[1] for v in videos],[None,None])
        self.assertIn('TRANSITION: NEW SCENE',videos[1][3])
        self.assertIn(self.original.name,videos[1][2])
        self.assertFalse(j['scenes'][1]['continuation'])

    def test_explicit_extend_overrules_wrong_generic_fresh_label(self):
        self.create(brief=self.payload['brief']+'\nCLIP 2: EXTEND CLIP 1')
        j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        videos=[v for v in self.calls if v[0]=='video']
        self.assertEqual(videos[1][1],j['scenes'][0]['file'])
        self.assertIn('TRANSITION: EXTEND CLIP 1',videos[1][3])

    def test_conflicting_explicit_extend_stops_before_media(self):
        self.locations=['Street','Office']
        self.create(brief=self.payload['brief']+'\nCLIP 2: EXTEND CLIP 1')
        j=self.execute()
        self.assertEqual(j['state'],'paused')
        self.assertIn('explicit EXTEND conflicts',j['error'])
        self.assertEqual(self.calls,[])
        self.assertEqual(j['spent_estimate'],0)

    def test_matching_setting_defaults_to_extend_but_deliberate_cut_is_new(self):
        j=self.create()
        prior={'number':1,'location':'Street','story_time':'Present','ending_location':'Street','ending_story_time':'Present'}
        row={'number':2,'location':'Street','story_time':'Present','continuation':False,'transition_reason':'Fresh generation'}
        self.assertTrue(af.boundary_route(j,row,prior)[0])
        row.update(opening_mode='new_scene',director_transition_reason='Fresh generation')
        self.assertTrue(af.boundary_route(j,row,prior)[0])
        row.update(director_transition_reason='Intentional discontinuity to a different simultaneous action separated by a hard narrative cut.')
        self.assertFalse(af.boundary_route(j,row,prior)[0])
        j['continuity']='all';row.update(location='Office',opening_mode='extend',continuation=True)
        self.assertFalse(af.boundary_route(j,row,prior)[0])

    def test_paused_routing_changes_preserve_submitted_clips_and_budget(self):
        j=self.create();j.update(phase='render',state='paused',spent_estimate=2.0)
        j['scenes']=[{'number':1,'location':'Street','story_time':'Present','state':'done','continuation':False,'takes':[{'task_id':'old'}],'file':'Clip 1.mp4'},{'number':2,'location':'Street','story_time':'Present','state':'pending','continuation':False,'takes':[]}]
        self.af.save(self.p,j,False)
        j=self.af.action(self.p,'recheck-continuity',{'id':j['id'],'confirm':True})
        self.assertTrue(j['scenes'][1]['continuation'])
        j=self.af.action(self.p,'set-clip-route',{'id':j['id'],'confirm':True,'number':2,'mode':'new_scene'})
        self.assertFalse(j['scenes'][1]['continuation'])
        self.assertEqual(j['scenes'][0]['takes'],[{'task_id':'old'}])
        self.assertEqual(j['spent_estimate'],2.0);self.assertEqual(self.calls,[])
        with self.assertRaisesRegex(ValueError,'already been submitted'):
            self.af.action(self.p,'set-clip-route',{'id':j['id'],'confirm':True,'number':1,'mode':'new_scene'})

    def test_single_pass_flags_bad_review_even_legacy_settings(self):
        self.clip_reviews=[{'pass':True,'score':90,'reason':'Good'},{'pass':False,'score':20,'reason':'Face changed'}]
        j=self.create(retakes=2);self.assertEqual(j['retakes'],0)
        j['retakes']=2
        self.af.save(self.p,j,False)
        j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        videos=[x for x in self.calls if x[0]=='video'];self.assertEqual(len(videos),2)
        self.assertEqual(videos[1][1],j['scenes'][0]['file'])
        self.assertEqual([len(r['takes']) for r in j['scenes']],[1,1])
        self.assertEqual(j['scenes'][1]['state'],'provisional')
        self.assertIn('Face changed',af.review_items(j)[0]['reason'])
    def test_minor_flagged_take_can_continue_without_new_generation_or_retake(self):
        self.clip_reviews=[{'pass':False,'score':89,'reason':'Minor prop placement mismatch'}]
        self.create();j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertEqual(j['scenes'][0]['state'],'provisional')
        videos=[v for v in self.calls if v[0]=='video'];self.assertEqual(len(videos),2)
        self.assertEqual(videos[1][1],j['scenes'][0]['file'])
        self.assertTrue(j['review_required'])
    def test_persistent_identity_failure_finishes_flagged_review_cut_safely(self):
        self.clip_reviews=[{'pass':False,'score':30,'reason':'Wrong face'}]
        self.create();j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'));self.assertEqual(j['scenes'][0]['state'],'provisional')
        videos=[x for x in self.calls if x[0]=='video']
        self.assertEqual(len(videos),2);self.assertIsNone(videos[-1][1])
        self.assertEqual(j['scenes'][1]['state'],'done')
        self.assertTrue(j['review_required']);self.assertFalse(j['partial_cut']);self.assertNotIn('publisher_id',j)
        self.assertEqual([x['number'] for x in af.review_items(j)],[1,2])
        self.assertIn('Wrong face',af.review_items(j)[0]['reason']);self.assertTrue(s.target(self.p,j['movie']).exists())

    def test_post_draft_retake_keeps_original_movie_and_reassembles(self):
        self.clip_reviews=[{'pass':False,'score':30,'reason':'Wrong face'},{'pass':False,'score':35,'reason':'Wrong face again'}]
        self.create();j=self.execute();old=j['movie']
        with patch.object(self.af,'start'):j=self.af.action(self.p,'retry-draft-clip',{'id':j['id'],'number':1,'confirm':True,'correction':'Exact face.'})
        j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'));self.assertEqual(j['scenes'][0]['state'],'done')
        self.assertNotEqual(j['movie'],old);self.assertTrue(s.target(self.p,old).exists());self.assertEqual(j['movie_versions'][0]['file'],old)
        self.assertEqual([x['number'] for x in af.review_items(j)],[2])
        self.assertNotIn('publisher_id',j)
        with patch.object(self.af,'start'):j=self.af.action(self.p,'retry-draft-clip',{'id':j['id'],'number':2,'confirm':True,'correction':'Match the corrected previous clip.'})
        j=self.execute();self.assertEqual(j['state'],'done',j.get('error'));self.assertFalse(j['review_required'])
        self.assertEqual(len(j['movie_versions']),2);self.assertEqual(j['publisher_id'],j['id'])

    def test_confirmed_failed_clip_keeps_rendering_and_labels_partial_cut(self):
        self.create()
        j=self.execute(status=lambda key,tid:{'status':'failed' if tid=='task-2' else 'done'},info=lambda path:{'duration':30,'fps':25,'audio':True})
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertEqual(j['scenes'][0]['state'],'missing');self.assertEqual(j['scenes'][1]['state'],'done')
        self.assertTrue(j['partial_cut']);self.assertTrue(j['review_required']);self.assertNotIn('publisher_id',j)
        self.assertIn('missing',af.review_items(j)[0]['reason'].lower())
        self.assertEqual(j['actual_duration'],30)
        videos=[v for v in self.calls if v[0]=='video'];self.assertEqual(len(videos),2);self.assertIsNone(videos[-1][1])

    def test_existing_rejected_location_falls_back_to_written_reference(self):
        j=self.create()
        with patch.object(s,'director_request',side_effect=self.request):self.af.make_outline(self.p,j);self.af.write_scenes(self.p,j)
        room={'id':'A2','name':'Workplace Break Room','kind':'location','appearance':'Quiet break room, cream wall and tables','originals':[],'voices':[],'source':None,'requires_original':False,'use_sheet':False,'review':{'pass':False,'score':61,'reason':'Incorrect number of chairs'}}
        with patch.object(s,'director_image',side_effect=self.image):
            room['sheet']=self.image(self.p,{'references':[]},'offline')
        j['assets'].append(room);j['scenes'][0]['cast_assets'].append('A2')
        j.update(state='paused');self.af.save(self.p,j,False)
        with patch.object(self.af,'start'):j=self.af.action(self.p,'resume',{'id':j['id']})
        j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'));self.assertTrue(j['assets'][1]['text_only'])
        self.assertIn('Workplace Break Room',j['assets'][1]['reference_note'])
        videos=[v for v in self.calls if v[0]=='video']
        self.assertIn('written visual reference',videos[0][3]);self.assertNotIn(room['sheet'],videos[0][2])

    def test_current_project_crowd_direction_uses_text_for_50_anonymous_extras(self):
        j=self.create()
        with patch.object(s,'director_request',side_effect=self.request):self.af.make_outline(self.p,j);self.af.write_scenes(self.p,j)
        j['assets'].append({'id':'A2','name':'The Crowd','kind':'character','appearance':'Multicultural anonymous bystanders','originals':[],'voices':[],'source':None,'requires_original':False,'sheet':None})
        j['scenes'][0]['cast_assets'].append('A2')
        j.update(state='paused');self.af.save(self.p,j,False)
        j=self.af.action(self.p,'set-crowd-size',{'id':j['id'],'count':50})
        self.assertEqual(j['crowd_size'],50);self.assertEqual(j['spent_estimate'],0)
        with patch.object(self.af,'start'):j=self.af.action(self.p,'resume',{'id':j['id']})
        j=self.execute();self.assertEqual(j['state'],'done',j.get('error'))
        self.assertEqual(len([v for v in self.calls if v[0]=='image']),1)
        video=[v for v in self.calls if v[0]=='video'][0]
        self.assertIn('approximately 50 diverse people',video[3]);self.assertIn('Do not insert this crowd into private flashbacks',video[3]);self.assertIn('anonymous extras only',video[3])
    def test_ambiguous_submission_not_retried(self):
        self.create()
        def fail(*a,**kw):raise TimeoutError('Unconfirmed provider call')
        j=self.execute(submit=fail)
        self.assertEqual(j['state'],'uncertain');self.assertEqual(j['inflight']['kind'],'video')
        with self.assertRaises(ValueError):self.af.action(self.p,'resume',{'id':j['id']})
    def test_budget_and_authorisation(self):
        with self.assertRaises(ValueError):self.create(confirm=False)
        with self.assertRaises(ValueError):self.create(budget=.01)
        with self.assertRaises(ValueError):self.create(brief='Produce a Seedance 2.6 movie starring Dexy.')
        self.assertIsNone(self.af.read(self.p))
    def test_pause_resume_before_provider_calls(self):
        j=self.create();self.af.action(self.p,'pause',{'id':j['id']});j=self.execute()
        self.assertEqual(j['state'],'paused');self.assertEqual(self.calls,[])
        with patch.object(self.af,'start'):self.af.action(self.p,'resume',{'id':j['id']})
        j=self.execute();self.assertEqual(j['state'],'done',j.get('error'))
    def test_reference_sheet_failure_falls_back_to_original(self):
        self.image_reviews=[{'pass':False,'score':40,'reason':'Face drift'},{'pass':False,'score':42,'reason':'Still different'}]
        self.create();j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertFalse(j['assets'][0]['use_sheet'])
        self.assertEqual(j['assets'][0]['sheet_attempts'],2)
        for v in [x for x in self.calls if x[0]=='video']:self.assertEqual(v[2],['Dexy Original.png'])
    def test_first_speaking_take_voice_locked_and_reused(self):
        self.dialogues=['Dexy: I have been waiting for this moment.','Dexy: Now I understand what happened.']
        self.create();j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        a=j['assets'][0];lock=a['voice_lock']
        self.assertEqual(lock['source_clip'],1)
        self.assertEqual(lock['source_file'],j['scenes'][0]['file'])
        self.assertEqual(len(self.voice_calls),1)
        self.assertTrue(self.voice_calls[0][2]['strict'])
        videos=[v for v in self.calls if v[0]=='video']
        self.assertEqual(videos[0][4],[])
        self.assertEqual(videos[1][4],[lock['file']])
        self.assertIn('Dexy LOCKED voice: @Audio1',videos[1][3])
        self.assertEqual(s.e.voice_duration(self.p/'Voices'/lock['file']),3)
        self.assertIn(lock['file'],s.memory(self.p)['Dexy'])
    def test_multiple_native_extensions_reuse_same_master_face_sheet_and_voice(self):
        self.dialogues=['Dexy: I have been waiting for this moment.','Dexy: Now I understand what happened.','Dexy: We must go together now.']
        self.locations=['Hallway']*3;self.story_times=['Night one']*3
        self.create(duration=90);j=self.execute(info=lambda path:dict(self.info(path),duration=90 if 'AutoFilm ' in path.name or '.autofilm-' in path.name else 30))
        self.assertEqual(j['state'],'done',j.get('error'))
        a=j['assets'][0];lock=a['voice_lock']
        videos=[v for v in self.calls if v[0]=='video']
        self.assertEqual(len(videos),3)
        self.assertEqual([v[1] for v in videos],[None,j['scenes'][0]['file'],j['scenes'][1]['file']])
        for v in videos:
            self.assertEqual(v[2],a['originals'][:2]+[a['sheet']])
        self.assertEqual(videos[0][4],[])
        for v in videos[1:]:
            self.assertEqual(v[4],[lock['file']])
            self.assertIn('MASTER REFERENCE PRIORITY',v[3])
            self.assertIn('not a softened or distorted copy of the preceding video',v[3])
            self.assertIn('not any vocal drift from @Video1',v[3])
        self.assertEqual(lock['source_clip'],1)
        self.assertEqual(len(self.voice_calls),1)
        self.assertEqual(len([v for v in self.calls if v[0]=='image']),1)
    def test_silent_intro_locks_only_first_speaking_clip(self):
        self.dialogues=['','Dexy: I have been waiting for this moment.']
        self.create();j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'));self.assertEqual(j['assets'][0]['voice_lock']['source_clip'],2)
        self.assertEqual(len(self.voice_calls),1)
        self.assertEqual(self.voice_calls[0][0],j['scenes'][1]['file'])
    def test_existing_voice_is_never_replaced(self):
        old=self.p/'Voices'/'Dexy original voice.wav';self.voice_extract(None,0,3,old)
        s.remember(self.p,'Dexy',[old.name])
        self.dialogues=['Dexy: I have been waiting for this moment.','Dexy: Now I understand.']
        self.create();j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'));self.assertEqual(self.voice_calls,[])
        self.assertEqual(j['assets'][0]['voices'],[old.name]);self.assertNotIn('voice_lock',j['assets'][0])
        for v in [x for x in self.calls if x[0]=='video']:self.assertEqual(v[4],[old.name])
    def test_uncertain_speaker_flags_clip_but_locks_later_accepted_voice(self):
        self.dialogues=['Dexy: I have been waiting for this moment.','Dexy: Now I understand.']
        self.voice_results=[[{'alias':'Dexy','start':2,'end':5,'confirmed':False,'reason':'Overlapping'}] for _ in range(1)]
        self.create();j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'));self.assertEqual(j['scenes'][0]['state'],'provisional');self.assertEqual(j['scenes'][1]['state'],'done')
        self.assertEqual(j['assets'][0]['voice_lock']['source_clip'],2)
        self.assertEqual(len(list((self.p/'Voices').glob('*.wav'))),1)
        self.assertEqual(len(self.voice_calls),2);self.assertEqual(len([v for v in self.calls if v[0]=='video']),2)
        self.assertTrue(j['review_required'])
    def test_bad_first_voice_does_not_trigger_paid_retake(self):
        self.dialogues=['Dexy: I have been waiting for this moment.','Dexy: Now I understand.']
        self.voice_results=[[{'alias':'Dexy','start':2,'end':5,'confirmed':False,'reason':'Overlapping'}]]
        self.create();j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'));self.assertEqual(len(self.voice_calls),2)
        self.assertEqual(j['assets'][0]['voice_lock']['source_task'],j['scenes'][1]['takes'][0]['task_id'])
        self.assertEqual(j['assets'][0]['voice_lock']['source_file'],j['scenes'][1]['file'])
        self.assertEqual(j['scenes'][0]['state'],'provisional')
        self.assertEqual(len([v for v in self.calls if v[0]=='video']),2)
    def test_legacy_job_backfills_first_accepted_speech(self):
        self.dialogues=['Dexy: I have been waiting for this moment.','Dexy: Now I understand.']
        self.create();j=self.execute();self.assertEqual(j['state'],'done',j.get('error'))
        old=j['assets'][0]['voice_lock']['file'];(self.p/'Voices'/old).unlink()
        j['assets'][0]['voices']=[];j['assets'][0].pop('voice_lock')
        j['scenes'][0]['takes'][0].pop('voice_analysis',None)
        self.af.save(self.p,j);self.voice_calls=[]
        with patch.object(s,'identify_voice_segments',side_effect=self.voice_analysis),patch.object(s.e,'info',side_effect=self.info),patch.object(s.e,'extract_voice',side_effect=self.voice_extract):
            self.af.backfill_voices(self.p,j,1)
        self.assertEqual(j['assets'][0]['voice_lock']['source_clip'],1);self.assertEqual(len(self.voice_calls),1)
    def test_overlapping_two_speakers_never_commit_either_sample(self):
        j=self.create();a1={'id':'A1','name':'Dexy','kind':'character','appearance':'Actor A','voices':[]};a2={'id':'A2','name':'Nicole','kind':'character','appearance':'Actor B','voices':[]}
        j['assets']=[a1,a2];row={'number':1,'cast_assets':['A1','A2'],'speakers':['A1','A2'],'dialogue':'Dexy: Good morning. Nicole: I am fine.','prompt':'Two actors speak.'}
        clip=self.p/'Media'/'first.mp4';clip.write_bytes(b'fake');take={'file':clip.name,'task_id':'task-voice','review':{'pass':True,'score':95,'reason':'Good'}}
        self.voice_results=[[{'alias':'Dexy','start':2,'end':5,'confirmed':True},{'alias':'Nicole','start':3,'end':6,'confirmed':True}]]
        with patch.object(s.e,'info',side_effect=self.info),patch.object(s,'identify_voice_segments',side_effect=self.voice_analysis):
            self.assertFalse(self.af.lock_voices(self.p,j,row,take))
        self.assertEqual(a1['voices'],[]);self.assertEqual(a2['voices'],[]);self.assertEqual(list((self.p/'Voices').glob('*.wav')),[])
    def test_actual_ffmpeg_voice_sample_preserves_original(self):
        clip=self.p/'Media'/'audio fixture.mp4';sample=self.p/'Voices'/'voice sample.wav'
        s.e.ff(['-f','lavfi','-i','color=c=blue:s=320x180:r=25','-f','lavfi','-i','sine=frequency=440:sample_rate=48000','-t','5','-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-c:a','aac',clip])
        original=clip.read_bytes();s.e.extract_voice(clip,1,4,sample,False)
        self.assertAlmostEqual(s.e.voice_duration(sample),3,delta=.03)
        self.assertTrue(self.af.audible_wav(sample));self.assertEqual(original,clip.read_bytes())
    def test_real_ffmpeg_assembly(self):
        paths=[]
        for i in range(2):
            f=self.p/'Media'/('small'+str(i)+'.mp4')
            s.e.ff(['-f','lavfi','-i','color=c=blue:s=320x180:r=25','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','1','-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-c:a','aac',f]);paths.append(f)
        j=self.create(prepare_publisher=False)
        j['scenes']=[{'file':x.name} for x in paths];j['phase']='assembly';j['allow_reencode']=True
        self.af.save(self.p,j);self.af.assembly(self.p,j)
        self.assertAlmostEqual(s.e.info(self.p/'Media'/j['movie'])['duration'],2,delta=.2)

if __name__=='__main__':unittest.main()
