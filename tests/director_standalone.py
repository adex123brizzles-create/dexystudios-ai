"""Run python tests/director_standalone.py from the repository root, offline."""
import ast,sys,tempfile,re,json,wave,threading,secrets,time
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
import engine as e
from PIL import Image
names=set('project_portrait_owners portrait_label_matches contextual_review media_display_names scene_discussion add_language_context interpret_scene_edit handle_chat standalone_correction standalone_proposal required_scene_assets target memory physique_locks voice_aliases prompt_clip_number clip_int clip_job_number project_script_index script_headings proposal_item proposal_prompt reference_mapping scene_reference_names clean_director apply_physique_locks wardrobe_reference_roles resolve_library_reference'.split())
for node in ast.walk(ast.parse(Path("studio_web.py").read_text())):
    if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='FRAME_HEADER' for t in node.targets):
        exec(compile(ast.Module(body=[node],type_ignores=[]),'offline','exec'))
    if isinstance(node,ast.FunctionDef) and node.name in names:
        exec(compile(ast.Module(body=[node],type_ignores=[]),'offline','exec'))
q='Drop it as new clip not extend'
for phrase in [q,'Do it as a new clip, not an extension','Make Clip 4 a new scene','New clip. Do not extend.','Dont extend it, make it a new clip']:
    assert standalone_correction(phrase),phrase
for phrase in ['Create a new clip','Do not make a new clip','Can you explain a new clip?', 'Extend the last clip','new clip or extend','Do not extend']:
    assert not standalone_correction(phrase)
script="""CLIP 4 — HOW MUCH DID HE HEAR?
DURATION: 30 SECONDS
FORMAT: 16:9 CINEMATIC
GENERATION: NATIVE EXTENSION OF CLIP 3
DEXY: "Richard, who are you begging like that?"
RICHARD: "Ah! Guy, you scared me!"
2 image references — Dexy and Richard.
2 voice references — Dexy and Richard.
1 native extension video source — Clip 3."""
old=dict(action='extend',source='Clip 3 - Take 2.mp4',seconds=30,clip_number=4,ratio='16:9',resolution='720p',model='seedance-2.6',references=['missing.png','Richard.png','Richard.wav','Dexy.wav','reference_boundary_scene_old.jpg'])
history=[dict(role='user',text=script),dict(role='assistant',text='review',approved_proposal=old)]
e.read_chat=lambda p:history
jobs_for_test={}
records=lambda p:jobs_for_test
clip_jobs=lambda p:{}
_CLIP_NUMBER=r'\d+(?!\w)'
require_project_identity=append_chat_items=lambda *a:None
validate_chat_message=lambda b:(b['text'],b['files'])
ACTIVE={};PENDING={};LOCK=threading.Lock();MAX_PRODUCTION_CHARS=12000
class Handler:
    def reply(self,obj):return obj
def replay(p):
    return handle_chat(Handler(),p,dict(text=q,mode='director',files=['missing.png',old['source']],production_mode={'action':'extend'}))['chat_reply']
with tempfile.TemporaryDirectory() as d:
    p=Path(d)
    for sub in ('Media','Voices'):(p/sub).mkdir()
    cast={}
    for name in ['Richard','Dexy']:
        cast[name]=[name+'.png',name+'.wav']
        Image.new('RGB',(480,480),'gray').save(p/'Media'/(name+'.png'))
        with wave.open(str(p/'Voices'/(name+'.wav')),'wb') as audio:
            audio.setparams((1,2,16000,0,'NONE','NONE'))
            audio.writeframes(bytes(3*16000*2))
    (p/'director_memory.json').write_text(json.dumps(cast))
    original=q
    for q in ["foeget native extension lets generate Clips 4 using reference images","Forget native extension, let's generate Clip 4 using reference images"]:
        assert standalone_correction(q)
        test=replay(p)['proposal']
        assert test['clip_number']==4 and test['action']=='video' and test['input_mode']=='reference'
        assert not test.get('source') and set(test['references'])==set(cast['Richard']+cast['Dexy'])
    history.extend([dict(role='user',text=q),dict(role='assistant',text='Message not completed')])
    q='Clip 4'
    retry=replay(p)['proposal']
    assert retry['action']=='video' and retry['input_mode']=='reference' and not retry.get('source')
    assert set(retry['references'])==set(cast['Richard']+cast['Dexy'])
    del history[-2:]
    q=original
    plan=replay(p)['proposal']
    mixed=dict(plan,input_mode='first',model='seedance-2.5',resolution='720p',retake_of='saved')
    assert clean_director(p,mixed,[],'Recreate clip 4',auto_voice=False)['input_mode']=='reference'
    assert plan['action']=='video' and 'source' not in plan and plan['clip_number']==4
    assert set(plan['references'])==set(cast['Richard']+cast['Dexy'])
    assert 'extension' not in plan['prompt'].lower() and 'Richard, who are you begging like that?' in plan['prompt']
    # Use the real provider request builders, replacing all external IO.
    assert '@Image 1' in plan['submitted_prompt'] and 'Director reference guide' in plan['submitted_prompt']
    sheet='reference_boundary_scene_mock.jpg'
    files=['Richard.png','Dexy.wav','Dexy.png',sheet,'Richard.wav']
    script='RICHARD: "Wait."\nDEXY: "Why?"'
    data=dict(action='video',model='seedance-2.6',references=files,prompt=script,voice_aliases=voice_aliases(p,files))
    body=proposal_prompt(data,p)
    assert body.startswith(script) and '@Image 1 — Richard' in body and '@Image 2 — Dexy' in body
    assert '@Image 3 — Boundary sheet' in body and '@Audio 1 — voice of Dexy' in body
    assert '@Audio 2 — voice of Richard' in body
    assert proposal_prompt(dict(data,prompt=body),p).count('[Director reference guide]')==1
    assert '@Image 1 — Dexy' in proposal_prompt(dict(data,references=files[1:]),p)
    assert '@Image 4 — Planned visual reference for Jasmine' in proposal_prompt(dict(data,images=[{'name':'Jasmine'}]),p)
    assert 'Unassigned visual' in proposal_prompt(dict(data,references=['unknown.png']),p)
    assert 'Director reference guide' not in proposal_prompt(dict(data,model='wan-3'),p)
    assert 'Director reference guide' not in proposal_prompt(dict(data,input_mode='first',references=['Dexy.png']),p)
    (p/'physique_locks.json').write_text(json.dumps({'Dexy':dict(face='Dexy.png',body='shape.jpg')}))
    roles=proposal_prompt(dict(data,references=['shape.jpg','Dexy.png']),p)
    assert '@Image 1 — Dexy — body proportions only' in roles and '@Image 2 — Dexy — face identity only' in roles
    (p/'physique_locks.json').unlink()
    from unittest.mock import patch
    image_paths=[p/'Media'/n for n in files if n.endswith(('.png','.jpg'))]
    audio_paths=[p/'Voices'/n for n in files if n.endswith('.wav')]
    source=p/'Media'/'previous.mp4'
    source.write_bytes(b'mock')
    upload=lambda path,*a:path.name
    calls=[]
    def capture(host,path,key,request):
        calls.append(request)
        return {'request_id':'test'}
    with patch.multiple(e,argo_upload=upload,argo_audio_upload=upload,argo_video_upload=upload,
                        api=capture,validate_voice_refs=lambda *a:None,info=lambda *a:dict(duration=10)):
        e.submit('test',data['model'],body,10,'720p','16:9',image_paths,'reference',audio_paths)
        extended=proposal_prompt(dict(data,action='extend',source=source.name),p)
        e.submit_extension('test',source,extended.removeprefix('Extend forward: '),10,'720p',
                           refs=image_paths,audio_refs=audio_paths,model=data['model'])
    assert calls[0]['prompt']==body and calls[1]['prompt']==extended and '@Video 1 — extension source' in extended
    for call in calls:
        assert call['reference_images']==['Richard.png','Dexy.png',sheet]
        assert call['reference_audios']==['Dexy.wav','Richard.wav']
    print('Seedance reference roles and mocked new-scene and native-extension requests passed.')
    # Simulate the planner only. Verify context and server actions independently of model quality.
    state=scene_discussion(history)
    before=set(PENDING)
    ack=contextual_review(p,'ok',[],history,state,dict(action='chat',message='Clip 4 is awaiting review.'))
    assert ack['text']=='Clip 4 is awaiting review.' and set(PENDING)==before
    assert 'approval' not in contextual_review(p,'redo that one',[],history,state,dict(action='retake',clip=88))
    assert contextual_review(p,'ok',[],history,state,dict(action='approve')) is None
    changed=contextual_review(p,'abeg use their photos instead',[],history,state,
                              dict(action='scene_edit',mode='standalone',clip=None))
    assert changed['standalone_clip']==4 and not changed['proposal'].get('source')
    assert set(changed['proposal']['references'])==set(plan['references'])
    more=history+[changed]
    revision=contextual_review(p,'Same lines, make Dexy angrier',[],more,scene_discussion(more),
                               dict(action='revise',clip=None))
    revised=revision['proposal']
    assert 'make Dexy angrier' in revised['prompt'] and 'who are you begging' in revised['prompt']
    assert revised['references']==changed['proposal']['references']
    print('Contextual acknowledgement, correction, revision and out-of-scope retake checks passed.')
    assert state['clip']==4 and state['source']=='Clip 3 - Take 2.mp4'
    phrase="Keep what they say. I want to shoot that whole thing from scratch, abeg."
    request={'messages':[{'role':'system','content':'test'}]}
    add_language_context(request,phrase,state)
    assert json.loads(request['messages'][-1]['content'])['latest_user_message']==phrase
    edit=dict(action='scene_edit',mode='standalone',clip=None,source_clip=None)
    result=interpret_scene_edit(p,edit,phrase,history,[old['source']],state)
    assert result['proposal']['action']=='video' and 'source' not in result['proposal']
    assert 'Richard, who are you begging' in result['proposal']['prompt']
    for unsafe in (dict(edit,approve=True),dict(edit,mode='submit'),dict(edit,clip=9),
                   dict(edit,mode='numbered',source_clip=4),dict(edit,source_clip=3)):
        assert 'approval' not in interpret_scene_edit(p,unsafe,phrase,history,[],state)
    def role_selection(p,request,chosen,h,scene_text,voice_intent):
        assert not chosen and 'EXTENSION OF CLIP 3' not in scene_text
        return {'intent':request}
    def prepare_voice_extension(p,roles,script,h,refine):
        assert not refine and roles['clip_number']==4
        return roles
    for how,num in [('latest',None),('numbered',2)]:
        out=interpret_scene_edit(p,dict(edit,mode=how,source_clip=num),'Pick up from the last one' if not num else 'Take it from 2',history,[],state)
        assert out['intent']==('Extend from the last clip' if not num else 'GENERATION: NATIVE EXTENSION OF CLIP 2')
    print('Context, structured corrections, conflicting sources and unauthorised actions passed.')
    (p/'director_memory.json').write_text('{}')
    rich='reference_Richard_Cast_Reference_Portrait_20545f0a.png'
    (p/'Media'/'Richard.png').rename(p/'Media'/rich)
    (p/'Media'/'Dexy.png').rename(p/'Media'/'stored.png')
    (p/'.media-display-names.json').write_text(json.dumps({'stored.png':'Dexy'}))
    q='Whats wrong,make this a new scene instead of extension same prompt just images'
    def pictures():
        return contextual_review(p,q,[],history,state,dict(action='scene_edit',mode='standalone',clip=None))
    standalone=pictures()['proposal']
    assert set(standalone['references'])=={rich,'stored.png'} and not standalone.get('source')
    assert 'who are you begging' in standalone['prompt'] and 'voice references' not in standalone['prompt']
    assert all(n in standalone['submitted_prompt'] for n in ['Richard —','Dexy —'])
    history.extend([dict(role='user',text=q),dict(role='assistant',text='Please link or select the project references for Dexy portrait, Richard portrait. No render started.')])
    q='Recreate clip 4'
    retry=replay(p)['proposal']
    assert set(retry['references'])=={rich,'stored.png'} and retry['action']=='video' and not retry.get('source')
    q=history[-2]['text']
    del history[-2:]
    opaque='asset_019.png'
    (p/'Media'/'stored.png').rename(p/'Media'/opaque)
    history.append(dict(role='assistant',approved_proposal=dict(references=[opaque],image_roles={opaque:'Dexy — face identity only. Use scripted wardrobe.'})))
    (p/'director_memory.json').write_text(json.dumps({'Richard Cast Reference Portrait':[rich]}))
    ext_script=script+'\n2 image references — Dexy and Richard.'
    refs=required_scene_assets(p,ext_script,[],repair=True)
    assert set(refs)=={opaque,rich},refs
    mapped=proposal_prompt(dict(action='extend',model='seedance-2.6',references=refs,source='Clip 4 - Take 3.mp4',prompt=ext_script),p)
    assert '@Image 1 — Dexy' in mapped and '@Image 2 — Richard' in mapped
    history.pop()
    (p/'director_memory.json').write_text('{}')
    jobs_for_test['clip5']=dict(saved='Clip 5.mp4',submission_receipt=dict(image_count=2,
        reference_files={'images':[rich,opaque]},submitted_prompt='Scene\n[Director reference guide]\n@Image 1 — Richard — face identity only.\n@Image 2 — Dexy — preserve this subject’s appearance.\n[/Director reference guide]'))
    assert required_scene_assets(p,ext_script,[],repair=True)==[opaque,rich]
    jobs_for_test['clip5']['submission_receipt']['image_count']=3
    try:required_scene_assets(p,ext_script,[],repair=True)
    except ValueError as ex:assert 'Dexy portrait' in str(ex)
    else:raise AssertionError('Mismatched receipt accepted')
    jobs_for_test.clear()
    print('Saved Clip 5 receipt, reversed image order and rejected mismatched count passed.')
    (p/'Media'/opaque).rename(p/'Media'/'stored.png')
    print('Approved image roles and labelled portrait recovery passed.')
    duplicate=p/'Media'/'Dexy_portrait.png'
    duplicate.write_bytes(b'other')
    assert 'choose a saved version' in pictures()['text']
    duplicate.unlink()
    (p/'Media'/rich).rename(p/'Media'/'Richard.png')
    (p/'Media'/'stored.png').rename(p/'Media'/'Dexy.png')
    (p/'director_memory.json').write_text(json.dumps(cast))
    q=original
    print('Images-only correction, unlinked project portraits and ambiguity passed.')
    (p/'Media'/'Dexy.png').unlink()
    assert 'Dexy portrait' in replay(p)['text']
    (p/'Voices'/'Richard.wav').unlink()
    assert 'Richard voice' in replay(p)['text']
    print('Passed standalone correction, lost portrait, missing voice, stale mode, no video source, exact dialogue.')
