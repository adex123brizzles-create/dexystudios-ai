"""Run from repo root. Test only a disposable proposal and local image files."""
import os,sys,tempfile,wave,json
from pathlib import Path
from unittest.mock import patch,MagicMock
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as root:
    os.environ['DEXY_DATA_DIR']=root
    with patch.dict(sys.modules,{k:MagicMock() for k in ['autopublisher','autofilm','film_editor','movie_intelligence']}):
        import studio_web as s
    p=Path(root)/'Yhe uninvited husband'
    (p/'Media').mkdir(parents=True)
    (p/'Voices').mkdir()
    script="""THE UNINVITED HUSBAND — CLIP 11
30 seconds | Seedance 2.5 | 480p | 16:9
GENERATION: NEW SCENE
No native extension. No previous scene environment references.
Automatically retrieve the established character portraits and voices for Dexy and Richard.
LOCATION:
Dexy's luxurious executive office, Lagos.
WARDROBE — NEW WORKING DAY:
DEXY — elegant light-grey tailored three-piece suit, crisp pale-blue dress shirt, navy-blue silk tie.
RICHARD — sophisticated chocolate-brown tailored suit, crisp ivory dress shirt, burnt-orange silk tie.
Character references are for facial identity and physique only.
0–6 SECONDS
DEXY:
"Two hundred million disappears from my account and suddenly reappears overnight?"
12–17 SECONDS
DEXY:
"And the auditors?"
RICHARD:
"They've confirmed the balance. Everything is intact."
24–30 SECONDS
DEXY:
"You're more than a friend to me. You're my brother."
No background music."""
    assert s.visual_attribute_review(script)
    assert not s.explicit_media_review(script)
    assert s.explicit_media_review('Check the wardrobe in Clip 10')
    cast={}
    for name in ['Dexy','Richard']:
        cast[name]=[name+'.png',name+'.wav']
        Image.new('RGB',(480,480)).save(p/'Media'/(name+'.png'))
        with wave.open(str(p/'Voices'/(name+'.wav')),'wb') as f:
            f.setparams((1,2,16000,0,'NONE','NONE'))
            f.writeframes(bytes(96000))
    (p/'director_memory.json').write_text(json.dumps(cast))
    (p/'Media'/'Clip 10 - Take 3.mp4').write_bytes(b'prior')
    (p/'jobs.jsonl').write_text(json.dumps(dict(task_id='t10',saved='Clip 10 - Take 3.mp4',clip_number=10)))
    s.set_take_review(p,'t10','approved')
    with patch.object(s,'frame_sources',side_effect=AssertionError),patch.object(s.e,'submit',side_effect=AssertionError):
        for version in (1,2):
            h=MagicMock()
            s.Handler.handle_chat(h,p,dict(text=script,mode='director',director_version=version))
            plan=h.reply.call_args.args[0]['chat_reply']['proposal']
            assert plan['clip_number']==11 and plan['action']=='video' and plan['prompt']==script
            assert set(plan['references'])==set(sum(cast.values(),[]))
            assert s.take_reviews(p)['approved']['10']=='t10'
    print('New scene, both Directors, saved cast and existing take approval passed')

    ambush="""THE UNINVITED HUSBAND — CLIP 17
THE AMBUSH
30 seconds | Seedance 2.5 | 480p | 16:9
GENERATION: NEW SCENE.
Automatically retrieve Dexy's established character portraits and voice. Retrieve Kobra's facial identity and voice from the previous scene with Chief Williams and the gang.
WARDROBE:
DEXY — Fitted navy-blue polo shirt, beige trousers.
KOBRA — Black fitted T-shirt and black tactical trousers.
0–6 SECONDS
Dexy drives alone.
DEXY:
"This Bayo will not kill me."
26–30 SECONDS
KOBRA:
"Open this door! Open this door now!"
No subtitles."""
    from shutil import copyfile
    copyfile(p/'Media'/'Richard.png',p/'Media'/'Clip_14_still.png')
    copyfile(p/'Voices'/'Richard.wav',p/'Voices'/'Kobra_voice.wav')
    cast['Kobra']=['Kobra_voice.wav']
    (p/'director_memory.json').write_text(json.dumps(cast))
    def request(text,version=2):
        handler=MagicMock()
        s.Handler.handle_chat(handler,p,dict(text=text,mode='director',director_version=version,files=['Dexy.png','Dexy.wav','Clip_14_still.png']))
        return handler.reply.call_args.args[0]['chat_reply']
    with patch.object(s,'director_request',side_effect=AssertionError),patch.object(s.e,'submit',side_effect=AssertionError):
        for text,version in [(ambush,1),(ambush,2),('Load Clip 17',2)]:
            reply=request(text,version)
            assert reply.get('approval') and reply['text']=='Clip 17',reply
            plan=reply['proposal']
            assert plan['prompt']==ambush and plan['clip_number']==17 and plan['action']=='video'
            assert set(plan['references'])=={'Dexy.png','Dexy.wav','Clip_14_still.png','Kobra_voice.wav'},plan['references']
        short=request('Render Clip 18 for 5 seconds with Dexy driving')
        assert short['production_draft']['seconds']==5 and not short.get('approval')
        failed=request(ambush.replace('480p','999p'))
        assert failed['production_draft']['prompt'].startswith('THE UNINVITED') and not failed.get('approval')
        assert not s.clip_review(p,'What would this cost?\n'+ambush,[])
    print('Ambush, attached still, automatic voice, reload, correction draft and no billing passed')
