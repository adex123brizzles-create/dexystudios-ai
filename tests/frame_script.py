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
    with patch.object(s,'director_auto_last',return_value=(last,prior,[])),patch.object(s,'check_current_sources'),patch.object(s,'append_chat_items'),patch.object(s.e,'submit') as submit:
        for version in (1,2):
            s.Handler.handle_chat(handler,p,dict(mode='director',director_version=version,text=script))
            plan=handler.reply.call_args.args[0]['chat_reply']['proposal']
            assert plan['references'][:2]==['Richard.png','Williams.png'] and len(plan['references'])==4
            assert plan['action']=='video' and plan['input_mode']=='reference' and script in plan['prompt']
            assert plan['references'][2].startswith('reference_boundary_') and plan['references'][3].startswith('reference_boundary_scene_')
            for n in plan['references'][2:]:Image.open(p/'Media'/n).verify()
            again=s.frame_views_review(p,plan,last['file'])['proposal']
            assert again['references']==plan['references'] and again['prompt']==plan['prompt']
        submit.assert_not_called()
    print('Both Director modes passed')
