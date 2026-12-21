"""Director continuation approval, reuse and durable queue — no provider calls."""
import os, tempfile, unittest, json
from unittest.mock import patch
os.environ['DEXY_DATA_DIR']=tempfile.mkdtemp(prefix='dexy-auto-director-')
import studio_web as s

class DirectorAutoTests(unittest.TestCase):
    def setUp(self):
        self.p=s.project(self.id().split('.')[-1][:65],create=True)
        for n in ('Clip 6.mp4','Dexy face.png','Dexy body.png','unused older.png'):(self.p/'Media'/n).write_bytes(b'test')
        self.patches=[patch.dict(s.KEYS,{'argo':'offline-test'}),patch.object(s.e,'info',return_value={'duration':30,'fps':25,'audio':True}),patch.object(s,'append_visual_context',return_value={'inspected':[],'omitted':[]})]
        for x in self.patches:x.start();self.addCleanup(x.stop)
        s.production_record(self.p,{'task_id':'old-six','clip_number':6,'saved':'Clip 6.mp4','kind':'generation','model':'seedance-2.5','seconds':30,'resolution':'720p','ratio':'16:9','prompt':'CLIP 6. Dexy waits near the waterfall.','production':{'references':['Dexy face.png','Dexy body.png'],'prompt':'CLIP 6. Dexy waits near the waterfall.','seconds':30,'ratio':'16:9'}})
        self.script='CLIP 7 [EXTEND] — mountain\nDexy moves carefully beside the creature along the trail. Keep the existing wardrobe and voice.\n\nCLIP 8 [NEW] — town\nA new character Mira waits under a tree in town, then waves to Dexy.'
        s.e.save_chat(self.p,[{'role':'user','text':self.script}])
        self.obj={'scenes':[{'number':7,'mode':'new','seconds':20,'prompt':'wrong','new_references':[]},{'number':8,'mode':'extend','seconds':30,'prompt':'wrong','new_references':['Mira']}],'new_references':[{'name':'Mira','prompt':'Portrait of a new character, Mira in a gray coat, natural lighting.'},{'name':'Dexy','prompt':'Unwanted recreation'}],'guidance':'Natural sound, retain all existing cast identities.'}
    def plan(self):
        with patch.object(s,'director_request',return_value=json.dumps(self.obj)):
            item=s.director_auto_plan(self.p,'Build the rest of the clips',[],s.e.read_chat(self.p))
        s.e.save_chat(self.p,s.e.read_chat(self.p)+[item])
        return item['director_auto_proposal']
    def payload(self,plan,**kw):
        return s.director_auto_payload(self.p,dict(proposal_id=plan['id'],**kw))
    def test_intent(self):
        for phrase in ('Build the rest of the clips','auto-continue','Finish the remaining movie','Generate clips 7 through 8'):self.assertTrue(s.director_auto_intent(phrase))
        for phrase in ('Clip 7','How do I build the rest?','Do not build the rest'):self.assertFalse(s.director_auto_intent(phrase))
    def test_existing_references_exact_script_and_clip_modes(self):
        plan=self.plan()
        self.assertEqual(plan['references'],['Dexy face.png','Dexy body.png'])
        self.assertEqual([x['mode'] for x in plan['scenes']],['extend','new'])
        self.assertTrue(plan['scenes'][0]['prompt'].startswith('CLIP 7 [EXTEND]'))
        self.assertNotIn('wrong',plan['scenes'][0]['prompt'])
        self.assertEqual([x['name'] for x in plan['new_references']],['Mira'])
        payload=self.payload(plan,new_references=['Mira'])
        job=s.production_prepare(self.p,payload)
        self.assertEqual([r['seconds'] for r in job['scenes']],[20,30])
        self.assertAlmostEqual(job['estimated_cap'],s.e.extension_estimate(20,20,'720p')[1]+30*s.e.MODELS['seedance-2.5']['720p']+s.e.IMAGE_RATES['gpt-image-2'])
        with self.assertRaises(ValueError):s.production_action(self.p,'start',payload)
        with self.assertRaises(ValueError):self.payload(plan,ratio='9:16')
        self.assertEqual(s.production_prepare(self.p,self.payload(plan,ratio='9:16',clip_modes={'7':'new'}))['ratio'],'9:16')
    def test_no_new_reference_without_approval(self):
        job=s.production_prepare(self.p,self.payload(self.plan()))
        self.assertEqual(job['new_references'],[])
    def test_reference_generated_once_and_only_used_in_relevant_clip(self):
        job=s.production_prepare(self.p,self.payload(self.plan(),new_references=['Mira']))
        job.update(id='director-auto-test',state='queued',pause_requested=False,assembly_file='unused.mp4');s.production_write(self.p,job)
        calls=[]
        def image(p,item,key):
            calls.append(('image',item['name']));(p/'Media'/'Mira.png').write_bytes(b'test');return 'Mira.png'
        def ext(key,path,prompt,sec,res,direction,context,refs,voices,generate_audio,**kw):
            calls.append(('extend',path.name,[x.name for x in refs]));return 'auto-seven'
        def fresh(key,model,prompt,sec,res,ratio,imgs,mode,voices,**kw):
            calls.append(('new',[x.name for x in imgs]));return 'auto-eight'
        def download(key,tid,out):out.write_bytes(b'fake');return out
        with patch.object(s,'director_image',side_effect=image),patch.object(s.e,'submit_extension',side_effect=ext),patch.object(s.e,'submit',side_effect=fresh),patch.object(s.e,'status',return_value={'status':'done'}),patch.object(s.e,'download',side_effect=download):
            s.production_worker(self.p,job['id'])
        result=s.production_read(self.p)
        self.assertEqual(result['state'],'done',result.get('error'))
        self.assertEqual(calls,[('image','Mira'),('extend','Clip 6.mp4',['Dexy face.png','Dexy body.png']),('new',['Dexy face.png','Dexy body.png','Mira.png'])])
        self.assertEqual(result['new_references'][0]['file'],'Mira.png')
        self.assertAlmostEqual(result['spent_estimate'],result['estimated_cap'])
    def test_image_uncertainty_no_retry(self):
        job=s.production_prepare(self.p,self.payload(self.plan(),new_references=['Mira']))
        job.update(id='director-auto-test',state='queued',pause_requested=False,assembly_file='unused.mp4');s.production_write(self.p,job)
        with patch.object(s,'director_image',side_effect=TimeoutError('uncertain')) as mock:
            s.production_worker(self.p,job['id']);s.production_worker(self.p,job['id'])
        self.assertEqual(mock.call_count,1)
        self.assertEqual(s.production_read(self.p)['state'],'uncertain')
