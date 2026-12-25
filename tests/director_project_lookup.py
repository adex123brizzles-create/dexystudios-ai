"""Offline test. Run python tests/director_project_lookup.py from the repository root."""
import ast, re, tempfile, types, json
from pathlib import Path

tree=ast.parse(Path("studio_web.py").read_text())
functions=set("retrieve_named_library_refs target memory physique_locks recovered_take_plans project_matches ranked_library reference_words reference_search resolve_library_reference".split())
for node in tree.body:
    if isinstance(node,ast.FunctionDef) and node.name in functions:
        exec(compile(ast.Module(body=[node],type_ignores=[]),"lookup","exec"))
e=types.SimpleNamespace(IMAGE={'.png','.jpg'},VIDEO={'.mp4'},read_chat=lambda p:[])
with tempfile.TemporaryDirectory() as root:
    p=Path(root)/'project'
    (p/'Media').mkdir(parents=True)
    (p/'Voices').mkdir()
    assets=[]
    def add(name,label=None):
        (p/('Voices' if name.endswith('.wav') else 'Media')/name).touch()
        assets.append(dict(project=p.name,name=name,display_name=label or name))
    for i in range(320):add(f'new_{i}.jpg')
    add('a.png','Richard')
    add('Richardson.png')
    add('b.wav')
    add('Richard_walk.mp4')
    add('lock.jpg')
    add('take.mp4')
    add('opaque.png')
    add('discarded.jpg')
    (p/'director_memory.json').write_text(json.dumps({'Richard':['b.wav','missing.wav']}))
    (p/'physique_locks.json').write_text(json.dumps({'Richard':{'body':'lock.jpg'}}))
    files=lambda project:assets
    jobs={'good':dict(saved='take.mp4',production=dict(prompt='RICHARD: Hello',references=['opaque.png'])),
          'bad':dict(saved='take.mp4',status='failed',production=dict(prompt='RICHARD: Hi',references=['discarded.jpg']))}
    clip_jobs=lambda p:jobs
    assets.append(dict(project='other',name='Richard_secret.png'))
    expected={'a.png','b.wav','Richard_walk.mp4','lock.jpg','opaque.png'}
    assert set(reference_search(p,"Show Richard’s references")['outputs'])==expected
    assert reference_search(p,"Find Richard's voice references")['outputs']==['b.wav']
    assert reference_search(p,"show Richard video files")['outputs']==['Richard_walk.mp4']
    assert reference_search(p,"show Richard and then generate references") is None
    ranked=ranked_library(p,"CLIP 2A\nDEXY: Richard!",assets,jobs)
    assert len(ranked)==150 and expected.issubset({a['name'] for a in ranked[:30]})
    assert resolve_library_reference(p,"Richard").name=='a.png'
    assert [a.name for a in retrieve_named_library_refs(p,"Attach Richard's voice from the Library",[])]==['b.wav']
    assert [a.name for a in retrieve_named_library_refs(p,"Use Richard’s portrait from Library",[])]==['a.png']
    add('other.png','Richard')
    try:resolve_library_reference(p,'Richard')
    except ValueError as ex:assert 'Multiple' in str(ex)
    else:raise AssertionError('duplicate label resolved silently')
    print('Passed large project, saved voice, renamed files, video, lock, take history, duplicate and isolation tests')
