"""Local ending replacement regression test."""
import sys,tempfile,os
from pathlib import Path
from unittest.mock import patch,MagicMock
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import json,shutil
with tempfile.TemporaryDirectory() as root:
    os.environ['DEXY_DATA_DIR']=root
    with patch.dict(sys.modules,{k:MagicMock() for k in ['autopublisher','autofilm','film_editor','movie_intelligence']}):
        import studio_web as s
    p=Path(root)/'movie'
    (p/'Media').mkdir(parents=True)
    src=p/'Media'/'Clip 10.mp4'
    s.e.ff(['-f','lavfi','-i','color=blue:s=320x180:d=30:r=12','-f','lavfi','-i','sine=duration=30','-threads','1',src])
    original=src.read_bytes()
    Image.new('RGB',(480,480)).save(p/'Media'/'Richard.png')
    prior=dict(model='seedance-2.5',seconds=30,resolution='480p',ratio='16:9',references=['Richard.png',src.name],prompt='CLIP 10\n0–20 SECONDS\nEarlier line\n20–30 SECONDS\nRichard whispers. Chief nods.')
    (p/'jobs.jsonl').write_text(json.dumps(dict(task_id='source',clip_number=10,saved=src.name,production=prior)))
    s.KEYS['argo']='offline'
    for version,t in [(1,5),(2,10)]:
        cmd=('Redo the last five-second part' if t==5 else "can you regenerate just the last 10 seconds of that video where we can start to say it's worth fifty billion")
        handler=MagicMock()
        with patch.object(s.e,'submit') as submit:
            s.Handler.handle_chat(handler,p,dict(mode='director',director_version=version,text=cmd,files=[src.name]))
            submit.assert_not_called()
        plan=handler.reply.call_args.args[0]['chat_reply']['proposal']
        saved=s.edited_proposal(p,plan,{})
        edit=s.production_snapshot(saved,saved['references'],saved['prompt'])['ending_edit']
        assert edit['cut']==30-t and saved['seconds']==t and src.name not in saved['references']
        assert 'Earlier line' not in saved['prompt'] and cmd in saved['prompt']
        tail=p/f'tail{t}.mp4'
        s.e.ff(['-f','lavfi','-i',f'color=red:s=320x180:d={t}:r=12','-threads','1',tail])
        dest=p/'Media'/f'new{t}.mp4'
        with patch.object(s.e,'download',return_value=tail):
            s.save_ending(p,'task',dest,edit)
        assert abs(s.e.info(dest)['duration']-30)<.15 and s.e.info(dest)['audio']
        for offset in (-.3,.3):
            still=p/'test.png'
            s.e.frame(dest,30-t+offset,still)
            r,g,b=Image.open(still).getpixel((5,5))
            assert (r>b)==(offset>0)
        assert original==src.read_bytes()
    assert s.ending_seconds('please replace the final ten seconds')==10
    print('5 and 10 second endings, approval, splice and original preservation passed')
