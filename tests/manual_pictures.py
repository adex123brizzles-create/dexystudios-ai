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
    with wave.open(str(p/'Voices'/'Richard.wav'),'wb') as a:
        a.setparams((1,2,16000,0,'NONE','NONE'))
        a.writeframes(bytes(96000))
    face=s._WILLIAMS_FACE_MASTER
    outfit=s._WILLIAMS_COSTUME_MASTER
    for f in [face,outfit,'Richard.png','reference_boundary_scene_old.jpg','phone.png','new.jpg','extra.jpg','Nicole.png']:
        Image.new('RGB',(480,480),'gray').save(p/'Media'/f)
    (p/'director_memory.json').write_text(json.dumps({'Richard':['Richard.png','Richard.wav'],'Chief Williams':[face],'Nicole':['Nicole.png']}))
    script='CLIP 7\nRichard and Chief Williams in the study.\n2 image references — Richard and Chief Williams.\n1 voice reference — Richard.'
    refs=['Richard.png',face,'reference_boundary_scene_old.jpg','Richard.wav']
    plan=s.clean_director(p,dict(action='video',model='seedance-2.5',resolution='480p',seconds=30,ratio='16:9',references=refs,prompt=script),[],script)
    extra=s.add_proposal_references(p,plan,dict(files=[outfit,'extra.jpg']))
    assert extra['references']==refs+[outfit,'extra.jpg']
    def replace(plan,pos,name):
        return s.replace_proposal_reference(p,plan,dict(file=plan['references'][pos-1],label='@Image '+str(pos),replacement=name))
    updated=replace(extra,1,'phone.png')
    updated=replace(updated,2,'new.jpg')
    reopened=s.edited_proposal(p,updated,{})
    assert reopened['references']==['phone.png','new.jpg',*refs[2:],outfit,'extra.jpg']
    assert reopened['prompt']==plan['prompt']
    assert '@Image 1 — Richard' in s.proposal_prompt(reopened)
    assert '@Image 2 — Chief Williams' in s.proposal_prompt(reopened)
    assert len(reopened['prompt'].split('WARDROBE PRIORITY'))<=2
    try:replace(plan,1,'Nicole.png')
    except ValueError:pass
    else:raise AssertionError('Conflicting character accepted')
    assert plan['references']==refs
    print('Clip 7 multi-add, replacements, revalidation, conflicting roles and originals passed')

    edits={'new.jpg':'Chief Williams — Use only his expression and beard.', 'reference_boundary_scene_old.jpg':'Office — Lighting only.','extra.jpg':'Richard — Navy suit only.'}
    saved=s.edit_image_guide(p,reopened,dict(instructions=edits))
    approved=s.edited_proposal(p,saved,{})
    for review in (saved,approved):
        assert review['image_roles']==saved['image_roles']
        assert review['references']==reopened['references']
        assert review['prompt']==reopened['prompt']
        for name,value in edits.items():
            assert review['image_roles'][name]==value and value in s.proposal_prompt(review)
    assert 'Lighting only.' not in s.proposal_prompt(reopened)
    for bad in [{'not-attached.png':'Other'},{'new.jpg':''}]:
        try:s.edit_image_guide(p,saved,dict(instructions=bad))
        except ValueError:pass
        else:raise AssertionError('Invalid assignment accepted')
    print('Manual descriptions, exact prompt, approval and invalid inputs passed')

    snapshot=s.production_snapshot(approved,approved['references'],s.proposal_prompt(approved))
    jobs={'failed-7':dict(production=snapshot,clip_number=7),'saved':dict(saved='a.mp4')}
    with patch.object(s,'records',return_value=jobs):
        review=s.recreate_failed_review(p,dict(task='failed-7',replace_review=True))
        assert review['clip_number']==7
        for key in ('prompt','references','image_roles'):
            assert review[key]==approved[key],key
        for task in ('saved','missing'):
            try:s.recreate_failed_review(p,dict(task=task,replace_review=True))
            except ValueError:pass
            else:raise AssertionError(task)

    sheet=replace(plan,2,outfit)
    for check in (sheet,s.edited_proposal(p,sheet,{})):
        assert check['references']==['Richard.png',outfit,*refs[2:]]
        assert 'Chief Williams' in check['image_roles'][outfit]
        assert s.wardrobe_reference_roles(p,check['references'],script)[0]==check['references']
    import io
    original=p/'Media'/face
    Image.new('RGB',(280,216)).save(original)
    with patch.object(s.e,'api',return_value=dict(upload_url='https://test',media_url='https://test')),patch.object(s.e.requests,'put',create=True) as put:
        put.return_value.status_code=200
        s.e.argo_upload(original,'test','seedance-2.5')
        assert Image.open(io.BytesIO(put.call_args.kwargs['data'])).size==(389,300)
        assert Image.open(original).size==(280,216)
    print('Williams replacement and minimum upload dimensions passed')
