"""Offline regression for a scripted question that previously triggered the calculator."""
import sys,tempfile,os
from pathlib import Path
from unittest.mock import patch,MagicMock
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import json
with tempfile.TemporaryDirectory() as root:
    os.environ['DEXY_DATA_DIR']=root
    with patch.dict(sys.modules,{k:MagicMock() for k in ['autopublisher','autofilm','film_editor','movie_intelligence']}):
        import studio_web as s
    p=Path(root)/'movie'
    (p/'Media').mkdir(parents=True)
    (p/'Voices').mkdir()
    s.KEYS['argo']='offline'
    title='THE UNINVITED HUSBAND — CLIP 13'
    assert s.prompt_clip_number(title)==13
    assert s.prompt_clip_number('Extension source — Clip 13') is None
    script="""THE UNINVITED HUSBAND — CLIP 14
30 seconds | Seedance 2.5 | 480p | 16:9
FRAME EXTENSION FROM CLIP 13.
Automatically retrieve the latest successful take of Clip 13.
KOBRA:
"No, Chief." """
    job=dict(task_id='job13',prompt=title,production=dict(prompt=title,references=[]))
    jobs=p/'jobs.jsonl'
    jobs.write_text(json.dumps(job)+'\n')
    handler=MagicMock()
    with patch.object(s.e,'status',return_value=dict(status='processing',progress=99)),patch.object(s.e,'submit',side_effect=AssertionError):
        s.Handler.handle_chat(handler,p,dict(text=script,mode='director'))
        assert s.e.read_chat(p)[-1]['waiting_frame_task']=='job13'
        name='generated_job13.mp4'
        s.e.ff(['-f','lavfi','-i','testsrc2=s=640x360:d=2','-threads','1',p/'Media'/name],30)
        with jobs.open('a') as f:print(json.dumps(dict(task_id='job13',saved=name)),file=f)
        s.resume_frame_review(p,'job13')
        s.resume_frame_review(p,'job13')
        history=s.e.read_chat(p)
        assert len([m for m in history if m.get('proposal')])==1,history[-1]['text']
        plan=history[-1]['proposal']
        assert plan['frame_source']==name and plan['clip_number']==14 and len(plan['references'])==2
        assert s.take_reviews(p)['approved']['13']=='job13'
        print('99% to saved to one Clip 14 review passed')
