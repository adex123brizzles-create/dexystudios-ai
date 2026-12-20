"""Offline AutoFilm tests. No real provider requests or paid jobs."""
import json, os, shutil, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack
from PIL import Image
os.environ.setdefault('DEXY_DATA_DIR',tempfile.mkdtemp(prefix='dexy-autofilm-tests-'))
import studio_web as s
import autofilm as af

class AutoFilmTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=patch.object(s,'ROOT',Path(self.temp.name));self.root.start();self.addCleanup(self.root.stop)
        self.keys=patch.dict(s.KEYS,{'argo':'offline-test','ai':'','gemini':''});self.keys.start();self.addCleanup(self.keys.stop)
        self.af=af.AutoFilm(s,poll_delay=0)
        self.p=s.project('New Movie',True)
        self.library=s.project('Cast Library',True)
        self.original=self.library/'Media'/'Dexy Original.png'
        Image.new('RGB',(100,100),'#826749').save(self.original)
        s.remember(self.library,'Dexy',[self.original.name])
        self.calls=[];self.clip_reviews=[];self.image_reviews=[];self.plan_calls=0
        self.payload=dict(brief='Produce a one-minute supernatural movie starring Dexy.',duration=60,resolution='480p',ratio='16:9',retakes=1,continuity='all',budget=45.0,confirm=True,prepare_publisher=True)
    def create(self,**kw):
        with patch.object(self.af,'start'):
            return self.af.begin(self.p,dict(self.payload,**kw))
    def request(self,req,key,timeout):
        system=req['messages'][0]['content'];data=json.loads(req['messages'][1]['content'][0]['text'])
        self.plan_calls+=1
        if 'full story with beginning' in system:
            return json.dumps(dict(title='The Lost Key',logline='A key reveals a secret.',story='Dexy finds a mysterious key and opens the locked door.',visual_style='cinematic naturalistic',beats=['Find the key','Open the door'],assets=[dict(name='Dexy',kind='character',appearance='Dark complexion, original face, cream shirt',catalogue_id=next(x['id'] for x in data['catalogue'] if x['alias']=='Dexy'),requires_original=True)],description='A mystery',tags=['film']))
        if 'corrected JSON scenes' in system:return json.dumps(data['draft'])
        if 'exactly one for every requested' in system:
            return json.dumps({'scenes':[dict(number=x['number'],title=x['beat'],cast_assets=['A1'],dialogue='',prompt='Dexy cautiously walks through the hallway holding the old key, looking into the shadows. Cinematic realistic action.',ending='Dexy looks at the door',continuation=x['number']>1) for x in data['requested_clips']]})
        if 'Examine only supplied stills' in system:return json.dumps(self.image_reviews.pop(0) if self.image_reviews else dict(pass_=True,score=95,reason='Consistent reference').__or__({'pass':True}))
        if 'strict visual continuity supervisor' in system:return json.dumps(self.clip_reviews.pop(0) if self.clip_reviews else {'pass':True,'score':92,'reason':'Visible identity consistent'})
        raise AssertionError(system)
    def image(self,p,item,key):
        self.calls.append(('image',tuple(item['references'])))
        f=s.e.unique(p/'Media','Sheet','.png')
        Image.new('RGB',(100,100),'#826749').save(f);return f.name
    def submit(self,key,model,prompt,seconds,res,ratio,refs,mode,audio_refs,receipt):
        self.calls.append(('video',None,[x.name for x in refs],prompt));return 'task-'+str(len(self.calls))
    def extend(self,key,path,prompt,seconds,res,direction,context,refs,voices,generate_audio,receipt):
        self.calls.append(('video',path.name,[x.name for x in refs],prompt));return 'task-'+str(len(self.calls))
    def info(self,path):
        return {'duration':60 if 'AutoFilm ' in path.name or '.autofilm-' in path.name else 30,'fps':25,'audio':True}
    def execute(self,**overrides):
        j=self.af.read(self.p)
        def download(key,tid,out):out.write_bytes(b'fake valid video');return out
        def join(paths,out):out.write_bytes(b'fake joined video');return out
        def sample(path,count,td):return [(7,self.original),(15,self.original)]
        def frame(path,t,out):shutil.copyfile(self.original,out);return t
        defaults=dict(director_request=self.request,director_image=self.image)
        eng=dict(submit=self.submit,submit_extension=self.extend,status=lambda *a:{'status':'done'},download=download,copy_join=join,info=self.info,probe=lambda *a:[{'codec_type':'video','width':854,'height':480}],samples=sample,frame=frame,ff=lambda *a,**kw:None)
        eng.update(overrides)
        with ExitStack() as stack:
            for name,fn in defaults.items():stack.enter_context(patch.object(s,name,side_effect=fn))
            for name,fn in eng.items():stack.enter_context(patch.object(s.e,name,side_effect=fn))
            stack.enter_context(patch.object(s.PUBLISHER,'register_finished',return_value=j['id']))
            s.ACTIVE[self.p.name]=j['id'];self.af.worker(self.p,j['id'])
        return self.af.read(self.p)
    def test_end_to_end_cast_and_actual_extension(self):
        self.create();j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertEqual(self.calls[0],('image',('Dexy Original.png',)))
        videos=[x for x in self.calls if x[0]=='video']
        self.assertEqual(videos[0][1],None)
        self.assertEqual(videos[1][1],j['scenes'][0]['file'])
        self.assertIn('Dexy Original.png',videos[0][2]);self.assertIn('Dexy Original.png',videos[1][2])
        self.assertIn('@Image1',videos[0][3])
        self.assertEqual(len(videos),2);self.assertEqual(j['publisher_id'],j['id'])
        self.assertEqual(j['text_calls'],6) # outline, script, critic, sheet review, 2 clip reviews
        self.assertEqual(self.original.read_bytes(),(self.p/'Media'/self.original.name).read_bytes())
        self.assertLessEqual(j['spent_estimate'],j['budget'])
    def test_automatic_retake_uses_original_and_previous(self):
        self.clip_reviews=[{'pass':True,'score':90,'reason':'Good'},{'pass':False,'score':20,'reason':'Face changed'},{'pass':True,'score':92,'reason':'Fixed'}]
        self.create();j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        videos=[x for x in self.calls if x[0]=='video'];self.assertEqual(len(videos),3)
        self.assertEqual(videos[1][1],videos[2][1])
        self.assertIn('Face changed',videos[2][3])
        self.assertEqual(len(j['scenes'][1]['takes']),2)
    def test_persistent_identity_failure_stops_before_next_clip(self):
        self.clip_reviews=[{'pass':False,'score':30,'reason':'Wrong face'},{'pass':False,'score':35,'reason':'Wrong face again'}]
        self.create();j=self.execute()
        self.assertEqual(j['state'],'paused');self.assertEqual(j['scenes'][0]['state'],'needs_review')
        self.assertEqual(len([x for x in self.calls if x[0]=='video']),2)
        self.assertEqual(j['scenes'][1]['state'],'pending')
    def test_ambiguous_submission_not_retried(self):
        self.create()
        def fail(*a,**kw):raise TimeoutError('Unconfirmed provider call')
        j=self.execute(submit=fail)
        self.assertEqual(j['state'],'uncertain');self.assertEqual(j['inflight']['kind'],'video')
        with self.assertRaises(ValueError):self.af.action(self.p,'resume',{'id':j['id']})
    def test_budget_and_authorisation(self):
        with self.assertRaises(ValueError):self.create(confirm=False)
        with self.assertRaises(ValueError):self.create(budget=.01)
        with self.assertRaises(ValueError):self.create(brief='Produce a Seedance 2.6 movie starring Dexy.')
        self.assertIsNone(self.af.read(self.p))
    def test_pause_resume_before_provider_calls(self):
        j=self.create();self.af.action(self.p,'pause',{'id':j['id']});j=self.execute()
        self.assertEqual(j['state'],'paused');self.assertEqual(self.calls,[])
        with patch.object(self.af,'start'):self.af.action(self.p,'resume',{'id':j['id']})
        j=self.execute();self.assertEqual(j['state'],'done',j.get('error'))
    def test_reference_sheet_failure_falls_back_to_original(self):
        self.image_reviews=[{'pass':False,'score':40,'reason':'Face drift'},{'pass':False,'score':42,'reason':'Still different'}]
        self.create();j=self.execute()
        self.assertEqual(j['state'],'done',j.get('error'))
        self.assertFalse(j['assets'][0]['use_sheet'])
        self.assertEqual(j['assets'][0]['sheet_attempts'],2)
        for v in [x for x in self.calls if x[0]=='video']:self.assertEqual(v[2],['Dexy Original.png'])
    def test_real_ffmpeg_assembly(self):
        paths=[]
        for i in range(2):
            f=self.p/'Media'/('small'+str(i)+'.mp4')
            s.e.ff(['-f','lavfi','-i','color=c=blue:s=320x180:r=25','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','1','-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-c:a','aac',f]);paths.append(f)
        j=self.create(prepare_publisher=False)
        j['scenes']=[{'file':x.name} for x in paths];j['phase']='assembly';j['allow_reencode']=True
        self.af.save(self.p,j);self.af.assembly(self.p,j)
        self.assertAlmostEqual(s.e.info(self.p/'Media'/j['movie'])['duration'],2,delta=.2)

if __name__=='__main__':unittest.main()
