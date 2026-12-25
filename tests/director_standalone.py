"""Run python tests/director_standalone.py from the repository root, offline."""
import ast,sys,tempfile,re,json,wave,threading,secrets,time
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
import engine as e
from PIL import Image
names=set('scene_discussion add_language_context interpret_scene_edit handle_chat standalone_correction standalone_proposal required_scene_assets target memory physique_locks voice_aliases prompt_clip_number clip_int clip_job_number project_script_index script_headings proposal_item proposal_prompt reference_mapping scene_reference_names clean_director apply_physique_locks wardrobe_reference_roles resolve_library_reference'.split())
for node in ast.walk(ast.parse(Path("studio_web.py").read_text())):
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
    q=original
    plan=replay(p)['proposal']
    mixed=dict(plan,input_mode='first',model='seedance-2.5',resolution='720p',retake_of='saved')
    assert clean_director(p,mixed,[],'Recreate clip 4',auto_voice=False)['input_mode']=='reference'
    assert plan['action']=='video' and 'source' not in plan and plan['clip_number']==4
    assert set(plan['references'])==set(cast['Richard']+cast['Dexy'])
    assert 'extension' not in plan['prompt'].lower() and 'Richard, who are you begging like that?' in plan['prompt']
    # Simulate the planner only. Verify context and server actions independently of model quality.
    state=scene_discussion(history)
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
    (p/'Media'/'Dexy.png').unlink()
    assert 'Dexy portrait' in replay(p)['text']
    (p/'Voices'/'Richard.wav').unlink()
    assert 'Richard voice' in replay(p)['text']
    print('Passed standalone correction, lost portrait, missing voice, stale mode, no video source, exact dialogue.')
