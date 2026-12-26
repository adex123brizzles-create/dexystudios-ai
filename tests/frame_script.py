"""Offline regression for a scripted question that previously triggered the calculator."""
import sys,tempfile,os
from pathlib import Path
from unittest.mock import patch,MagicMock
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
script="""THE UNINVITED HUSBAND — CLIP 8
THE PRICE OF SILENCE
30 seconds | Seedance 2.5 | 480p | 16:9
FRAME EXTENSION FROM CLIP 7.
Use the final frame of Clip 7 for visual continuity. No native video extension.
WARDROBE:
Richard — identical suit.
Chief Williams — identical traditional attire.
24–30 SECONDS
CHIEF WILLIAMS:
"Good. Now tell me... how much would it cost to buy Dexy's company?"
End on Richard's stunned face."""
with tempfile.TemporaryDirectory() as root:
    os.environ['DEXY_DATA_DIR']=root
    with patch.dict(sys.modules,{k:MagicMock() for k in ['autopublisher','autofilm','film_editor','movie_intelligence']}):
        import studio_web as s
    p=Path(root)/'movie'
    (p/'Media').mkdir(parents=True)
    still='reference_boundary_test.png'
    for f in ['Richard.png','Williams.png',still]:
        Image.new('RGB',(480,480)).save(p/'Media'/f)
    assert s.production_calculator(script) is None
    assert s.production_calculator(script.replace('"','')) is None
    assert s.production_calculator('How much would a 30 second Seedance 2.5 video cost at 480p?')
    prior=dict(references=['Richard.png','Williams.png','reference_boundary_old.png','old.mp4'])
    last=dict(clip_number=7,file='Clip 7.mp4')
    handler=MagicMock()
    s.e.ff(['-f','lavfi','-i','testsrc2=s=640x360:d=2','-threads','1',p/'Media'/last['file']],30)
    import json,shutil
    jobs=p/'jobs.jsonl'
    def add(n,i,status='done'):
        name=f'Clip {n} - Take {i}.mp4'
        shutil.copy(p/'Media'/last['file'],p/'Media'/name)
        with jobs.open('a') as f:print(json.dumps(dict(task_id=f't{n}_{i}',clip_number=n,saved=name,production=prior,status=status,submitted_at=100*n+i)),file=f)
    for i in (1,2,3):add(7,i)
    s.set_take_review(p,'t7_1','approved')
    add(7,4,'failed')
    assert s.latest_saved_take(p,7)[0]['task_id']=='t7_3'
    assert s.latest_saved_take(p,7,2)[0]['task_id']=='t7_2'
    import director_v2
    assert director_v2.pick(s.take_options(p),7)['task_id']=='t7_3'
    for suffix,expected in [('',3),(' - Take 2',2)]:
        cmd='CLIP 8\nGENERATION: NATIVE EXTENSION OF CLIP 7'+suffix
        role=s.role_selection(p,cmd,[],[],scene_text=cmd)
        assert role['extension_source']==f'Clip 7 - Take {expected}.mp4',role
    with patch.object(s.e,'submit') as submit:
        for version in (1,2):
            s.Handler.handle_chat(handler,p,dict(mode='director',director_version=version,text=script))
            plan=handler.reply.call_args.args[0]['chat_reply']['proposal']
            assert plan['references'][:2]==['Richard.png','Williams.png'] and len(plan['references'])==4
            assert plan['action']=='video' and plan['input_mode']=='reference' and script in plan['prompt']
            assert plan['references'][2].startswith('reference_boundary_') and plan['references'][3].startswith('reference_boundary_scene_')
            for n in plan['references'][2:]:Image.open(p/'Media'/n).verify()
            assert s.take_reviews(p)['approved']['7']=='t7_3'
            assert plan['frame_source']=='Clip 7 - Take 3.mp4'
            again=s.frame_views_review(p,plan,plan['frame_source'])['proposal']
            assert again['references']==plan['references'] and again['prompt']==plan['prompt']
        add(8,1)
        assert s.frame_script_review(p,script,[])['proposal']['frame_source']=='Clip 7 - Take 3.mp4'
        new=dict(approval='review',proposal=dict(action='video',clip_number=9))
        s.approve_on_advance(p,[dict(role='user',text='Clip 9'),new])
        assert s.take_reviews(p)['approved']['8']=='t8_1'
        import wave
        (p/'Voices').mkdir(exist_ok=True)
        cast={}
        for actor in ['Dexy','Bayo']:
            cast[actor]=[actor+'.png',actor+'.wav']
            Image.new('RGB',(480,480),'gray').save(p/'Media'/(actor+'.png'))
            with wave.open(str(p/'Voices'/(actor+'.wav')),'wb') as audio:
                audio.setparams((1,2,16000,0,'NONE','NONE'))
                audio.writeframes(bytes(3*16000*2))
        (p/'director_memory.json').write_text(json.dumps(cast))
        prior=dict(references=[])
        add(15,1)
        continuation="""THE UNINVITED HUSBAND — CLIP 16

30 seconds | Seedance 2.5 | 480p | 16:9

GENERATION: FRAME EXTENSION FROM CLIP 15.

Automatically retrieve the latest successful take of Clip 15. Use its final frame and environment images for visual continuity. No native video extension.

Automatically retrieve the established character portraits and voices of Dexy and Bayo.

LOCATION:
Maintain the exact location, furniture, lighting, background and seating positions established in Clip 15.

WARDROBE:
DEXY — Preserve the exact outfit, clothing colours, footwear, wristwatch and wedding band from Clip 15. Maintain his established physique, hairstyle and beard. No earrings.

BAYO — Preserve the exact outfit, clothing colours, footwear, accessories and hairstyle from Clip 15.

STORY CONTINUITY:
Bayo has already requested a loan of two hundred thousand naira and sent Dexy his account number. Continue their conversation naturally without repeating the previous dialogue.

0–6 SECONDS

Dexy looks at Bayo incredulously.

DEXY:
"Bayo, what happened to the hundred thousand I gave you last month?"

BAYO:
"Last month? Are we still in last month?"

6–12 SECONDS

Dexy bursts into laughter.

DEXY:
"So every month, I must give you money?"

BAYO:
"Is it every month you make money or once a year?"

12–19 SECONDS

Dexy shakes his head, thoroughly amused.

DEXY:
"Why don't you just come and work for me?"

Bayo immediately becomes serious.

BAYO:
"Dexy, please. Let's not allow money to destroy this family."

19–25 SECONDS

DEXY:
"How?"

BAYO:
"Today you're my cousin. Tomorrow you'll start calling me stupid in front of your staff."

25–30 SECONDS

Dexy laughs uncontrollably.

Bayo checks his phone and looks back at Dexy with genuine concern.

BAYO:
"You're laughing, but I've not seen any alert."

Dexy stops laughing and stares at him in disbelief.

Bayo impatiently checks his phone again.

End on Dexy's hilarious reaction.

PERFORMANCE AND CINEMATOGRAPHY:

Premium cinematic Nigerian comedy-drama.
Natural Nigerian English with authentic Lagos expressions.
Bayo is shamelessly entitled, witty and completely serious about his ridiculous arguments.
Dexy genuinely loves his cousin and finds him effortlessly entertaining.
Maintain their warm family chemistry.
Natural facial expressions and believable body language.
Use intimate reaction shots and alternating over-the-shoulder camera angles.
Excellent comedic timing without unnecessary pauses.
Accurate lip synchronisation and speaker assignment.
Preserve established facial identities throughout.
No exaggerated slapstick.
No artificial laughter.
No background music.
No subtitles.
No fade to black."""
        assert s.frame_script_review(p,continuation,[])
        for version in (1,2):
            s.Handler.handle_chat(handler,p,dict(mode='director',director_version=version,text=continuation))
            plan=handler.reply.call_args.args[0]['chat_reply']['proposal']
            assert plan['frame_source']=='Clip 15 - Take 1.mp4'
            assert set(plan['references'][:4])==set(cast['Dexy']+cast['Bayo']) and plan['references'][-1].startswith('reference_boundary_scene_')
        partial=dict(plan,references=plan['references'][:4],prompt=continuation)
        partial.pop('frame_source')
        repaired=s.proposal_item(p,partial)['proposal']
        assert repaired['frame_source']=='Clip 15 - Take 1.mp4' and len(repaired['references'])==6
        edited=s.edited_proposal(p,repaired,{})
        assert edited['frame_source']==repaired['frame_source']
        with patch.object(s,'edited_proposal',return_value=partial):
            try:s.proposal_item(p,partial)
            except ValueError as exc:assert 'both continuity images' in str(exc)
            else:raise AssertionError('Incomplete review passed validation')
        add(20,1)
        add(12,2)
        with jobs.open('a') as f:
            print(json.dumps(dict(task_id='t12_2',clip_number=12,saved='Clip 12 - Take 2.mp4',production=prior,status='done',submitted_at=4000)),file=f)
        add(50,1,'failed')
        relative=continuation.replace('CLIP 15','THE LAST GENERATED CLIP').replace('Clip 15','the previous clip')
        for version in (1,2):
            s.Handler.handle_chat(handler,p,dict(mode='director',director_version=version,text=relative))
            latest=handler.reply.call_args.args[0]['chat_reply']['proposal']
            assert latest['frame_source']=='Clip 12 - Take 2.mp4'
            assert latest['clip_number']==16 and latest['references'][-1].startswith('reference_boundary_scene_')
        assert s.frame_script_review(p,continuation,[])['proposal']['frame_source']=='Clip 15 - Take 1.mp4'
        (p/'Media'/'Clip 15 - Take 1.mp4').unlink()
        shutil.copy(p/'Media'/last['file'],p/'Media'/'scene.mp4')
        s.save_media_display_names(p,{'scene.mp4':'Clip 15 - Take 3.mp4'})
        for version in (1,2):
            s.Handler.handle_chat(handler,p,dict(mode='director',director_version=version,text=continuation))
            recovered=handler.reply.call_args.args[0]['chat_reply']['proposal']
            assert recovered['frame_source']=='scene.mp4' and len(recovered['references'])==6
        s.save_media_display_names(p,{'scene.mp4':'Clip 14.mp4'})
        try:s.continuity_take(p,15)
        except ValueError:pass
        else:raise AssertionError('Substituted another clip')
        s.save_media_display_names(p,{})
        remaining=[line for line in jobs.read_text().splitlines() if json.loads(line)['task_id']!='t15_1']
        remaining.append(json.dumps(dict(task_id='legacy',prompt='DEXY: Hi\nBAYO: Hello',saved='scene.mp4',submitted_at=6000,status='done')))
        jobs.write_text('\n'.join(remaining)+'\n')
        assert s.continuity_take(p,15,command=continuation)[0]['file']=='scene.mp4'
        submit.assert_not_called()
    print('Both Director modes passed')
