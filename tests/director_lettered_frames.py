"""Run from repository root with python tests/director_lettered_frames.py.
Isolate the chat handler from server startup, storage, and billable providers.
"""
import math,ast,re,types,json,tempfile
from pathlib import Path
src=ast.parse(Path("studio_web.py").read_text())
names="interpret_scene_edit scene_discussion standalone_correction last_chat_video role_descriptions role_normalize character_labels voice_aliases prompt_clip_number numbered_voice_instruction extension_declarations scene_reference_names clip_job_number clip_int frame_request new_scene_header lettered_source frame_sources handle_chat script_message role_selection latest_chat_extension extension_voice_roles is_extension_scene extract_director_frames".split()
for n in ast.walk(src):
    if isinstance(n,ast.FunctionDef) and n.name in names:exec(compile(ast.Module(body=[n],type_ignores=[]),'test','exec'))
h=[dict(role='user',text='THE UNINVITED HUSBAND\nCLIP 2A — THE PROMOTION'),dict(role='assistant',approved_proposal={'prompt':'office'}),dict(role='assistant',task_id='a'),dict(role='assistant',voice_extension={'awaiting_selection':True})]
jobs={'a':dict(prompt='office',saved='a.mp4'),'b':dict(prompt='CLIP 2B',saved='b.mp4'),'bad':dict(prompt='CLIP 2A',status='failed',saved='bad.mp4'),'2':dict(prompt='CLIP 2',saved='2.mp4')}
e=types.SimpleNamespace(read_chat=lambda p:h,VIDEO={'.mp4'},IMAGE={'.png'},info=lambda s:dict(duration=30),samples=lambda *a:[(3,'a')],image_data=lambda x:'test',unique=lambda p,n,s:p/(n+s))
target=lambda p,n:p/'Media'/n
clip_jobs=records=lambda p:jobs
saved_clip=lambda p,t,r:r['saved']
require_project_identity=director_stage=append_chat_items=lambda *a:None
ACTIVE={}
validate_chat_message=lambda b:(b['text'],[])
KEYS={'argo':'mock'}
DIRECTOR_MODEL='mock'
memory=lambda p:{}
director_request=lambda *a:'{"index":1}'
def frame(s,t,o):
    assert s.name=='a.mp4'
    o.write_text('mock')
    return t
e.frame=frame
self=types.SimpleNamespace(reply=lambda r:r)
with tempfile.TemporaryDirectory() as d:
    p=Path(d);(p/'Media').mkdir()
    for q in ["Extract a clear still image of Dexy from the original successful Clip 2A in this project.\nAutomatically select the sharpest frame showing his face and charcoal grey suit.\nDisplay the extracted image here with a download button.\nFrame extraction only. No video generation.","Automatically analyse the original successful Clip 2A and extract the clearest, sharpest frame showing Dexy's face and upper body in his charcoal grey suit.\nUse this still as an additional identity and wardrobe reference for Clip 2B.\nKeep the original Clip 2A as the native extension video source.\nRetain both characters' approved image and voice references.\nDo not use either failed extension.\nDo not change the script.\nDo not request a timestamp.\nDo not generate yet.\nShow me the extracted still and updated reference list first.","Just add a still of dexy from 2a"]:
        assert handle_chat(self,p,dict(text=q,mode='director'))['references']==['a_reference_frame.png']
    print('3 chat replays passed')
    assert frame_request('Extract a frame from clip 2A at 5 seconds')==('time',5)
    assert not frame_request('Extend clip 2A')
    assert new_scene_header('CLIP 2A\nGENERATION: NEW SCENE\nPreserve final frame for native extension')
    assert frame_sources(p,[],'clip 2B',True)[0].name=='b.mp4'
    files=lambda p:[dict(name=j['saved']) for j in jobs.values()]
    role_video_candidates=role_thread=lambda *a:[]
    voice_role_declaration=voice_request=lambda *a:None
    _CLIP_NUMBER=r'\d+(?!\w)'
    assert role_selection(p,'CLIP 2B\nGENERATION: NATIVE EXTENSION OF CLIP 2A',[],h)['extension_source']=='a.mp4'
    jobs['dup']=dict(prompt='CLIP 2A',saved='dup.mp4')
    for key in ['2A','2C']:
        try:lettered_source(p,key)
        except ValueError:pass
        else:raise AssertionError(key)
    jobs['a']['review_status']='approved'
    assert lettered_source(p,'2A').name=='a.mp4'
    print('source, extension, ambiguity, approval, timing and mode passed')

    script="""THE UNINVITED HUSBAND
CLIP 4 — HOW MUCH DID HE HEAR?
DURATION: 30 SECONDS
FORMAT: 16:9 CINEMATIC
GENERATION: NATIVE EXTENSION OF CLIP 3
DEXY (curiously):
"Richard, who are you begging like that?"
RICHARD:
"Ah! Guy, you scared me!"
REFERENCE COUNT:
2 image references — Dexy and Richard.
2 voice references — Dexy and Richard.
1 native extension video source — Clip 3.
Use only approved references belonging to this project."""
    jobs['three']=dict(clip_number=3,saved='three.mp4',production={'references':['richard.png','chief.wav']})
    jobs['failed']=dict(clip_number=3,saved='failed.mp4',status='failed')
    jobs['wrong']=dict(clip_number=3,saved='wrong.mp4',review_status='rejected')
    memory=lambda p:{'Dexy':['dexy.png','dexy.wav'],'Richard':['richard.png','richard.wav']}
    assert extension_declarations(script)=={'3'}
    for line in ['GENERATION: NATIVE EXTENSION OF CLIP 3','1 native extension video source — Clip 3.']:
        assert extension_declarations(line)=={'3'}
    for q in (script,script.replace(' OF CLIP 3',' FROM CLIP 3'),script.split('1 native extension')[0],script.replace('GENERATION: NATIVE EXTENSION OF CLIP 3','')):
        roles=role_selection(p,q,[],h,scene_text=q,voice_intent=q,source_hint='a.mp4')
        assert roles['extension_source']=='three.mp4' and not roles['voice_sources']
        assert set(roles['references'])=={'dexy.png','richard.png','dexy.wav','richard.wav'},roles
    for q in (script.replace('Clip 3.', 'Clip 5.'),script.replace('3','9')):
        try:role_selection(p,q,[],h)
        except ValueError:pass
        else:raise AssertionError('unsafe source fallback')
    jobs['dup3']=dict(clip_number=3,saved='second.mp4')
    try:role_selection(p,script,[],h)
    except ValueError as ex:assert 'several' in str(ex)
    else:raise AssertionError('ambiguous take')
    jobs['three']['review_status']='approved'
    assert role_selection(p,script,[],h)['extension_source']=='three.mp4'
    print('Clip 4 native source, both portraits, both WAVs, conflicts and ambiguity passed')
    for q in ['Extend from the last clip','Please extend my latest saved video.',
              'Continue from the previous clip','GENERATION: NATIVE EXTENSION OF THE LAST CLIP']:
        assert latest_chat_extension(q),q
    assert not latest_chat_extension('DEXY: "Extend from the last clip."')
    assert not latest_chat_extension('Extend from Clip 3')
    jobs.clear()
    jobs.update(old=dict(saved='old.mp4',submitted_at=10),
                good=dict(saved='good.mp4',submitted_at=20,production={'references':['chief.wav']}),
                failed=dict(saved='failed.mp4',submitted_at=30,status='failed'),
                rejected=dict(saved='rejected.mp4',submitted_at=40,review_status='rejected'),
                deleted=dict(saved='trash.mp4',submitted_at=50,deleted_output=True),
                empty=dict(saved='empty.mp4',submitted_at=60),
                pending=dict(saved='pending.mp4',submitted_at=70,status='processing'))
    for job in jobs.values():
        (p/'Media'/job['saved']).write_bytes(b'' if job['saved']=='empty.mp4' else b'mock')
    history=[dict(role='assistant',task_id=t) for t in jobs]+[dict(role='assistant',outputs=['preview.mp4'])]
    q='Extend from the last clip'
    roles=role_selection(p,q,[],history,scene_text=script,source_hint='old.mp4')
    assert roles['extension_source']=='good.mp4' and roles['voice_sources']==[]
    assert set(roles['references'])=={'dexy.png','richard.png','dexy.wav','richard.wav'}
    assert last_chat_video(p,[])[0].name=='good.mp4'
    assert last_chat_video(p,history,['good.mp4'])[0].name=='old.mp4'
    jobs['old']['submitted_at']=20
    try:last_chat_video(p,[])
    except ValueError:pass
    else:raise AssertionError('tied timestamps with no ordering')
    assert last_chat_video(p,history)[0].name=='good.mp4'
    jobs.clear()
    try:last_chat_video(p,history)
    except ValueError:pass
    else:raise AssertionError('preview substituted for saved take')
    print('Latest clip override, saved cast, failed jobs, missing history and ambiguity passed')

    jobs.update(a=dict(saved='Clip 3 - Take 2.mp4',clip_number=3,review_status='approved'),
                b=dict(saved='office.mp4',clip_number=3,save_target='Clip 3 - Take 3.mp4'))
    for job in jobs.values():(p/'Media'/job['saved']).write_bytes(b'video')
    def prepare_voice_extension(p,roles,script,h,refine):
        assert not refine and 'who are you begging' in script
        return roles
    project_script_index=lambda h:dict(clips={4:dict(text=script)})
    edit=dict(action='scene_edit',mode='numbered',source_clip=3,clip=4)
    state=dict(clip=4,mode='extend')
    q='Use Clip 3 – Take 3 as the extension source for Clip 4'
    for plan in [edit,dict(edit,source_take=3)]:
        out=interpret_scene_edit(p,plan,q,history,[],state)
        assert out['extension_source']=='office.mp4' and out['clip_number']==4,out
        assert set(out['references'])=={'dexy.png','richard.png','dexy.wav','richard.wav'}
    assert 'extension_source' not in interpret_scene_edit(p,dict(edit,source_take=2),q,history,[],state)
    jobs['b'].pop('save_target')
    files=lambda p:[dict(name=j['saved'],display_name=j.get('label')) for j in jobs.values()]
    jobs['b']['label']='Clip 3 — Take 3'
    q='Extend from Clip 3, Take 3'
    assert role_selection(p,q,[],history)['extension_source']=='office.mp4'
    for flag in [dict(status='failed'),dict(status='processing'),dict(deleted_output=True),dict(review_status='rejected'),dict(clip_number=9)]:
        original=jobs['b'].copy()
        jobs['b'].update(flag)
        try:role_selection(p,q,[],history)
        except ValueError as ex:assert 'Take 2' in str(ex),ex
        else:raise AssertionError(flag)
        jobs['b']=original
    jobs['c']=dict(saved='Clip 3 - Take 3.mp4',clip_number=3)
    (p/'Media'/jobs['c']['saved']).write_bytes(b'video')
    try:role_selection(p,q,[],history)
    except ValueError as ex:assert 'multiple' in str(ex)
    else:raise AssertionError('duplicate label')
    print('Explicit take, renamed files, approval conflict, invalid jobs and duplicate labels passed')
