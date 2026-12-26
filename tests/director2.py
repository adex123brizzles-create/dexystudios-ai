"""Offline Director 2 integration replay. Synthetic project. Provider decisions are fixtures."""
import json,sys,tempfile,os,wave,subprocess
from pathlib import Path
from unittest.mock import patch,MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image
with tempfile.TemporaryDirectory() as root:
    os.environ['DEXY_DATA_DIR']=root
    with patch.dict(sys.modules,{k:MagicMock() for k in ['autopublisher','autofilm','film_editor','movie_intelligence']}):
        import studio_web as s
    sys.modules["studio_web"]=s
    import director_v2 as agent
    s.KEYS['argo']='fake'
    p=Path(root)/'sample';p.mkdir()
    for sub in ['Media','Voices']:(p/sub).mkdir()
    script="""CLIP 4 — OFFICE
DURATION: 30 seconds
WARDROBE: Keep both navy suits.
DEXY: "The auditors are coming."
RICHARD: "What?"
2 image references — Dexy and Richard.
2 voice references — Dexy and Richard.
1 native extension video source — Clip 3."""
    cast={}
    for name in ['Richard','Dexy','Nicole']:
        cast[name]=[name+'.png',name+'.wav']
        Image.new('RGB',(480,480),'gray').save(p/'Media'/(name+'.png'))
        with wave.open(str(p/'Voices'/(name+'.wav')),'wb') as audio:
            audio.setparams((1,2,16000,0,'NONE','NONE'))
            audio.writeframes(bytes(3*16000*2))
    (p/'director_memory.json').write_text(json.dumps(cast))
    src='Clip 3 - Take 3.mp4'
    subprocess.run([s.e.FF,'-loglevel','error','-f','lavfi','-i','testsrc2=size=640x360:rate=8','-t','4','-pix_fmt','yuv420p',str(p/'Media'/src)],check=True)
    rows=[dict(clip_number=3,file='clip 3.mp4',review_status='rejected'),dict(clip_number=3,file=src,review_status='approved')]
    s.take_options=lambda p:rows
    s.director_extension_lineage=lambda p,source:(0,{})
    old=dict(clip_number=4,action='extend',source=src,model='seedance-2.6',seconds=30,resolution='720p',ratio='16:9',input_mode='reference',references=['Dexy.png','Richard.png','Richard.wav','Dexy.wav'],prompt=script)
    def reset():
        s.e.save_chat(p,[dict(role='user',text=script),dict(role='assistant',text='Review',proposal=old)])
    reset()
    count=0
    def send(text,*decisions,files=None):
        global count
        count+=1
        seq=iter(decisions)
        def model(req,*args):
            s.response_request(req,False)
            return json.dumps(next(seq))
        with patch.object(s,'director_request',side_effect=model),patch.object(s.e,'argo_upload',side_effect=AssertionError):
            handler=MagicMock()
            handler.reply=lambda obj:obj['chat_reply']
            item=s.Handler.handle_chat(handler,p,dict(text=text,files=files or [],mode='director',director_version=2))
            assert item.get('director_version')==2,item
            assert next(seq,None) is None
            return item
    for q in ['Hello','Hi','reload the prompt','show me the prompt for clip 4','reload proposal','reopen the last draft','show references']:
        item=send(q)
        if 'prompt' in q:assert item['text']==script
        if 'proposal' in q or 'draft' in q:assert item['proposal']['source']==src,item
    fixed=send("carry on from 3 using the last picture and the room, no video",
               dict(action='prepare',clip=4,mode='frames',source_clip=3))
    plan=fixed['proposal']
    assert plan['frame_source']==src and not plan.get('source') and plan['action']=='video'
    assert set(old['references'])<=set(plan['references']) and len(plan['references'])==6
    assert 'SET CONTINUITY:' in plan['prompt'] and 'native extension video source' not in plan['prompt']
    reset()
    def action(**kw):return dict(action='prepare',clip=4,**kw)
    for q,only in [('foeget native extension lets generate Clips 4 using reference images',False),
                   ('Drop it as new clip not extend',False),('Just use images only then',True),
                   ('Whats wrong,make this a new scene instead of extension same prompt just images',True)]:
        reset()
        item=send(q,*(() if s.standalone_correction(q) or q.startswith('Just use') else (action(mode='new',images_only=only),)),files=[src])
        plan=item['proposal']
        assert plan['action']=='video' and 'source' not in plan and plan['input_mode']=='reference'
        assert set(plan['references'])==set(['Richard.png','Dexy.png']+([] if only else ['Richard.wav','Dexy.wav']))
        assert 'The auditors are coming.' in plan['prompt'] and 'navy suits' in plan['prompt']
        assert '@Image 1 — Dexy' in plan['submitted_prompt'] and '@Image 2 — Richard' in plan['submitted_prompt']
    for q in ['Recreate clip 4','Clip 4']:
        item=send(q,*(() if q.startswith('Recreate') else (action(mode='keep'),)))
        assert item['proposal']['action']=='video' and len(item['proposal']['references'])==2,item
    reset()
    item=send('Use Clip 3 Take 3 for Clip 4')
    assert item['proposal']['source']==src,item
    assert item['proposal'].get('boundary_reference'),item
    item=send('Use Clip 3 Take 2',action(mode='extend',source_clip=3,take=2))
    assert 'did not substitute' in item['text'] and not item.get('approval')
    item=send('Bring that back',dict(action='inspect',clip=4),dict(action='proposal'))
    assert item['proposal']['source']==src
    assert 'Richard.png' in send('Where is his portrait?',dict(action='search',query='Richard'))['outputs']
    assert send('Why is it failing?',dict(action='answer',message='I found a source mismatch.'))['text']=='I found a source mismatch.'
    assert 'approval' not in send('do not generate yet',dict(action='approve'))
    assert 'approval' not in send('Hi')
    assert not agent.valid(s,p,'../Richard.png')
    reset()
    item=send('Extend from the last clip',dict(action='prepare',mode='extend'))
    assert item['proposal']['source']==src,item
    assert s.automation_resume_command(dict(mode='director',text='continue automation'))
    reset()
    # Ambiguity must persist through short retries and never choose a wrong take.
    item=send('Use Clip 3 Take 2 for Clip 4')
    assert not item.get('approval')
    assert 'did not substitute' in send('retry')['text']
    reset()
    locks=p/'physique_locks.json'
    locks.write_text(json.dumps({'Richard':dict(face='lost.png',body='shape.png',physique='normal')}))
    Image.new('RGB',(480,480),'gray').save(p/'Media'/'shape.png')
    restored=send('Just use images only then')['proposal']
    assert {'shape.png','Richard.png','Dexy.png'}==set(restored['references'])
    assert 'PHYSIQUE LOCK' in restored['prompt']
    locks.unlink()
    reset()
    (p/'Media'/'Richard.png').rename(p/'Media'/'unidentified.png')
    missing=send('Just use images only then')
    assert 'Richard portrait' in missing['text'] and not missing.get('approval'),missing
    (p/'Media'/'unidentified.png').rename(p/'Media'/'Richard.png')
    assert not send('retry')['proposal'].get('source')
    reset()
    old['input_mode']='first'
    assert send('Drop it as new clip not extend')['proposal']['input_mode']=='reference'
    old['input_mode']='reference'
    reset()
    # A current project file cannot be guessed from an unsafe path or stale attachment.
    assert not agent.valid(s,p,'../Dexy.png')
    assert 'source' not in send('Just use images only then',files=['deleted.mp4'])['proposal']
    reset()
    three=script.replace('2 image references — Dexy and Richard','3 image references — Dexy, Richard and Nicole')
    s.e.save_chat(p,[dict(role='assistant',text='review',proposal=dict(old,prompt=three))])
    assert len(send('Just use images only then')['proposal']['references'])==3
    reset()
    s.director_extension_lineage=lambda p,source:(2,{})
    s.director_auto_last=lambda p:(rows[1],{},rows)
    item=send('Extend from the last clip',dict(action='prepare',mode='extend'))
    assert item['proposal']['action']=='video' and 'source' not in item['proposal']
    s.director_extension_lineage=lambda p,source:(0,{})
    reset()
    for q in ['Stich all','Join all clips']:
        assert s.all_saved_join_request(q)
    for q in ["Extract Jasmine's voice from approved Clip 23. She is the first person to speak.","Extract voice samples for Guardian Angel from approved Clip 02."]:
        assert s.voice_request(q)['aliases'],q
    assert s.frame_request('Just add a still of dexy from 2a')[0]=='visual'
    assert s.automation_resume_command(dict(mode='director',text='continue automation'))
    assert not s.automation_resume_command(dict(mode='director',text='do not continue automation'))
    assert send('Find Richard',dict(action='inspect',query='Richard'),dict(action='references'))['outputs']
    # Exercise dedicated commands at the HTTP handler boundary. No remote analysis.
    def special(q,names):
        handler=MagicMock()
        handler.reply=lambda obj:obj
        return s.Handler.handle_chat(handler,p,dict(text=q,mode='director',director_version=2,files=names))
    with patch.object(s,'director_request',side_effect=AssertionError):
        frame=special('Extract the final frame',[src])
        assert (p/'Media'/frame['references'][0]).is_file()
        with patch.object(s,'take_options',return_value=[dict(file=src,review_status='approved')]),patch.object(s,'voice_candidates',return_value=([],[])) as vc:
            for q,name in [("Extract Jasmine's voice from approved Clip 23. She is the first person to speak.","Jasmine"),("Extract voice samples for Guardian Angel from approved Clip 02.","Guardian Angel")]:
                assert special(q,[])['ok']
                assert vc.call_args.args[1].name==src and vc.call_args.args[2]==[name],vc.call_args
        with patch.object(s,'bulk_join_proposal',return_value=dict(role='assistant',text='Join review')) as join:
            for q in ['Stich all','Join all clips']:assert special(q,[])['ok']
            assert join.call_count==2
        with patch.object(s,'append_chat_items') as log:
            assert 'No operation' in special('I approve',[])['chat_reply']['text']
    reset()
    with patch.object(s,'take_options',return_value=[dict(rows[-1],task_id='old')]),patch.object(s,'recovered_take_plans',return_value={'old':dict(old,clip_number=3,prompt='Clip 3 original')}):
        assert send('Reload prompt for clip 3')['text']=='Clip 3 original'
    with patch.object(s,'director_request',side_effect=RuntimeError('rate limit')):
        assert 'rate limit' in special('can we do this another way?',[])['chat_reply']['text']
        assert send('Reload the prompt')['text']==script
    query='He is in thr clip where chief Williams was with the gang'
    jobs={'meeting':dict(saved=src,clip_number=13,prompt='Chief Williams meets his gang.\nKOBRA:\n"No, Chief."'),
          'wrong':dict(saved=src,clip_number=10,prompt='Chief Williams meets Richard.'),
          'lost':dict(saved=src,clip_number=14,status='failed',prompt='Chief Williams with his gang')}
    hits=s.scene_candidates(p,query,[dict(role='assistant',text='Where is Kobra?')],jobs)
    assert len(hits)==1 and hits[0]['clip']==13 and hits[0]['scripted_speakers']==['KOBRA'],hits
    assert not s.scene_candidates(p,'Use Clip 10 with Chief Williams',[],jobs)
    with patch.object(s,'extract_director_frames',return_value=({'role':'assistant','text':'Review'},['face.png'])) as frame,patch.object(s,'voice_candidates',return_value=([{'name':'voice.wav'}],[])) as audio:
        query="Extract Kobra's clear face still and voice from Clip 3 - Take 3.mp4. He is the man in black."
        handler=MagicMock()
        s.Handler.handle_chat(handler,p,dict(mode='director',director_version=2,text=query))
        assert frame.call_args.args[2]==[p/'Media'/src] and audio.call_args.args[1:3]==(p/'Media'/src,['Kobra'])
        assert handler.reply.call_args.args[0]['references']==['face.png','voice.wav']
    # Replay the follow-up without an attachment. Generate real local test media;
    # only the model decisions and speaker evidence are simulated.
    reset()
    movie='Clip 14.mp4'
    s.e.ff(['-f','lavfi','-i','testsrc2=s=320x180:r=8:d=4','-f','lavfi','-i','sine=frequency=400:duration=4','-threads','1',p/'Media'/movie],30)
    prompt='Chief Williams with the gang\nKOBRA:\n"No, Chief."\nCHIEF WILLIAMS:\n"Do we have a problem?"'
    (p/'jobs.jsonl').write_text(json.dumps(dict(task_id='meeting14',saved=movie,clip_number=14,status='done',production=dict(prompt=prompt)))+'\n')
    s.e.save_chat(p,[dict(role='user',text='Recover Kobra’s face and voice for Clip 17. He is the man in black.'),
                     dict(role='assistant',text='Which scene has Kobra?')])
    original=s.memory(p)
    evidence=[dict(alias='Kobra',start=0.1,end=2.7,confirmed=True,matched_dialogue='No, Chief.',heard_words='No Chief')]
    with patch.object(s,'identify_voice_segments',return_value=(evidence,4)),patch.object(s.e,'submit',side_effect=AssertionError):
        review=send('He is in thr clip where chief Williams was with the gang',
            dict(action='inspect',query='Kobra'),dict(action='inspect',query='Chief Williams with gang'),
            dict(action='inspect_source',source_clip=14),
            dict(action='recover_character',source_clip=14,character='Kobra',portrait=True,voice=True,cue='man in black'),
            dict(index=2,reason='test selection'))
    assert review['reference_review']['source']==movie and len(review['outputs'])==2,review
    Image.open(s.target(p,review['outputs'][0])).verify()
    assert 2.5<s.e.voice_duration(s.target(p,review['outputs'][1]))<2.8
    assert s.memory(p)==original and not review.get('approval')
    confirm=dict(project_id=s.project_identity(p),character='Kobra',files=review['outputs'],confirm=True)
    for invalid in [dict(confirm,character='Dexy'),dict(confirm,project_id='other'),dict(confirm,confirm=False)]:
        try:s.accept_character_review(p,invalid)
        except ValueError:pass
        else:raise AssertionError('Accepted unrelated references')
    assert s.accept_character_review(p,confirm)['references']==review['outputs']
    assert s.memory(p)['Kobra']==review['outputs']
    loop=dict(action='inspect',query='Chief Williams')
    assert 'repeated' in send('Find that meeting',loop,loop)['text']
    assert 'unavailable' in send('Look into the conversation',dict(action='submit'))['text']
    reset()
    repaired=send('Make my draft a fresh scene after checking which clip the meeting was in',
        dict(action='inspect_source',source_clip=99),dict(action='inspect_source',source_clip=14),
        dict(action='prepare',clip=4,mode='new'))
    assert repaired['proposal']['action']=='video' and 'source' not in repaired['proposal']
    reset()
    failed=send('Use the same script and keep Nicole in it too',
        dict(action='prepare',clip=4,mode='new',seconds=999),
        dict(action='inspect',clip=4),
        dict(action='prepare',clip=4,mode='new',seconds=5))
    assert not failed.get('approval') and failed.get('director2_retry'),failed
    print(count,'Director 2 chat turns passed')
