"""Offline regression: python tests/director_scene_sheet.py from repository root.
Optional FACE_FIXTURE points at a clear, square headshot for group-shot tests.
"""
import ast,sys,os,tempfile,hashlib,secrets,math
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
import engine as e
from PIL import Image
for node in ast.parse(Path('studio_web.py').read_text()).body:
    if isinstance(node,ast.FunctionDef) and node.name in {'scene_sheet','scene_direction','boundary_reference'}:
        exec(compile(ast.Module(body=[node],type_ignores=[]),'sheet','exec'))
target=lambda p,n:p/'Media'/n
check_current_sources=lambda p,n:None
with tempfile.TemporaryDirectory() as d:
    p=Path(d)
    (p/'Media').mkdir()
    src=target(p,'source.mp4')
    def sheet(images=()):
        return boundary_reference(p,src.name,'seedance-2.6',10,'720p','16:9',images,[],1,native=True)
    e.ff(['-f','lavfi','-i','testsrc2=size=480x270:rate=8:duration=3','-threads','1',src])
    before=src.read_bytes()
    item=sheet()
    assert item and item['scene_sheet'] and 1<=len(item['position'])<=4,item
    assert sheet()['file']==item['file'] and sheet(['x.jpg']*30) is None
    assert src.read_bytes()==before
    assert '@Image4' in scene_direction(4)
    for count in (2,3) if os.getenv('FACE_FIXTURE') else ():
        # Repeat the same fixture in different positions to test group detection only.
        face=Image.open(os.environ['FACE_FIXTURE']).convert('RGB').resize((220,220))
        for i in range(4):
            img=Image.new('RGB',(720,406),('black','navy','gray','maroon')[i])
            if i==1:
                for j in range(count):img.paste(face,(20+j*230,75))
            elif i:img.paste(face.resize((360,360)),(170,20))
            img.save(p/f'{i}.png')
        e.ff(['-framerate','1','-i',p/'%d.png','-r','10','-pix_fmt','yuv420p','-threads','1',src])
        result=sheet()
        print(count,result)
        assert result['scene_sheet'] and any(1<=x<2 for x in result['position'])
        assert min(result['position'])>=1 and result['file']!=item['file']
    e.ff(['-f','lavfi','-i','color=black:size=360x640:rate=8:duration=2','-threads','1',src])
    assert sheet() is None
    print('scene sheet, source preservation, cache, blank and capacity checks passed')
