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
        add(15,1)
        continuation="""THE UNINVITED HUSBAND — CLIP 16
30 seconds | Seedance 2.5 | 480p | 16:9
GENERATION: FRAME EXTENSION FROM CLIP 15.
Automatically retrieve the latest successful take of Clip 15. Use its final frame and environment images for visual continuity. No native video extension.
Automatically retrieve the established character portraits and voices of Dexy and Bayo.
WARDROBE:
Preserve the exact clothing colours from Clip 15.
BAYO:
"You're laughing, but I've not seen any alert." """
        assert s.frame_script_review(p,continuation,[])
        for version in (1,2):
            s.Handler.handle_chat(handler,p,dict(mode='director',director_version=version,text=continuation))
            plan=handler.reply.call_args.args[0]['chat_reply']['proposal']
            assert plan['frame_source']=='Clip 15 - Take 1.mp4'
            assert len(plan['references'])==4 and plan['references'][-1].startswith('reference_boundary_scene_')
        partial=dict(plan,references=plan['references'][:2],prompt=continuation)
        partial.pop('frame_source')
        repaired=s.proposal_item(p,partial)['proposal']
        assert repaired['frame_source']=='Clip 15 - Take 1.mp4' and len(repaired['references'])==4
        edited=s.edited_proposal(p,repaired,{})
        assert edited['frame_source']==repaired['frame_source']
        with patch.object(s,'edited_proposal',return_value=partial):
            try:s.proposal_item(p,partial)
            except ValueError as exc:assert 'both continuity images' in str(exc)
            else:raise AssertionError('Incomplete review passed validation')
        submit.assert_not_called()
    print('Both Director modes passed')
