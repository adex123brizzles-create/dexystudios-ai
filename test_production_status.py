"""Offline selected-take lineage and actual-media audit tests."""
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import studio_web as s

class AwarenessTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=patch.object(s,'ROOT',Path(self.tmp.name));root.start();self.addCleanup(root.stop)
        self.p=s.project('Movie',True)
    def take(self,n,tid,source=None,approve=True):
        file=tid+'.mp4';(self.p/'Media'/file).write_bytes(b'fake')
        plan={'action':'extend' if source else 'video','model':'seedance-2.5','seconds':10,'resolution':'480p','ratio':'16:9','input_mode':'reference','references':[],'prompt':'Exact prompt for '+tid}
        if source:plan.update(source=source,context=10,direction='forward')
        s.production_record(self.p,{'task_id':tid,'clip_number':n,'saved':file,'production':s.production_snapshot(plan,[],plan['prompt']),'kind':'extension' if source else 'generation'})
        if approve:s.set_take_review(self.p,tid,'approved')
        return file
    def map(self):
        with patch.object(s.e,'info',return_value={'duration':10}):
            return {r['clip']:r for r in s.production_status(self.p)['clips']}
    def test_corrected_source_propagates_only_recorded_dependencies(self):
        a=self.take(8,'old8');b=self.take(9,'old9',a);self.take(10,'old10',b);self.take(11,'fresh11')
        self.take(8,'new8',approve=False)
        self.assertEqual(self.map()[9]['state'],'selected')
        s.set_take_review(self.p,'new8','approved')
        rows=self.map()
        self.assertEqual([rows[n]['state'] for n in (8,9,10,11)],['selected','stale','stale','selected'])
        self.assertEqual(rows[9]['dependencies'][0]['file'],a)
        with patch.object(s.e,'info',return_value={'duration':10}),patch.object(s,'wallet_balance',return_value={'available':0.01}):
            status=s.production_status(self.p,include_wallet=True)
        self.assertEqual(status['next_step']['clip'],9);self.assertFalse(status['next_step']['within_wallet'])
        self.assertIn('Insufficient',s.status_message(status))
        self.assertTrue(s.approved_selection(self.p,8,11)[1])
    def test_automation_boundary_does_not_require_manual_approval(self):
        source=self.take(80,'source80',approve=False)
        self.take(81,'approved81',source)
        s.production_write(self.p,{'id':'auto','state':'rendering','director_auto':True,'source':source,'scenes':[{'number':81,'state':'pending'},{'number':82,'state':'pending'}]})
        rows=self.map()
        self.assertEqual(rows[80]['state'],'selected')
        self.assertIn('automation source',rows[80]['selection'])
        self.assertEqual(rows[81]['state'],'selected')
        self.assertNotIn('80',s.take_reviews(self.p)['approved'])
    def test_reuse_approved_clip_preserves_alternate_task_and_spend(self):
        source=self.take(80,'source80',approve=False)
        name=self.take(81,'approved81',source)
        job={'id':'auto','state':'rendering','director_auto':True,'source':source,'spent_estimate':2.66,'scenes':[{'number':81,'state':'rendering','task_id':'duplicate81','estimate':2.63},{'number':82,'state':'pending'}]}
        s.production_write(self.p,job)
        with patch.object(s.e,'info',return_value={'duration':30}):
            self.assertTrue(s.production_reuse_saved_take(self.p,job,0))
        self.assertEqual(job['scenes'][0]['file'],name)
        self.assertEqual(job['scenes'][0]['task_id'],'approved81')
        self.assertEqual(job['scenes'][0]['alternate_tasks'][0]['task_id'],'duplicate81')
        self.assertEqual(job['spent_estimate'],2.66)
        self.assertEqual(job['scenes'][1]['state'],'pending')
    def test_never_switch_already_submitted_child(self):
        self.take(81,'approved81')
        job={'director_auto':True,'state':'rendering','scenes':[{'number':81,'state':'done','task_id':'duplicate81'},{'number':82,'state':'rendering','task_id':'task82'}]}
        self.assertFalse(s.production_reuse_saved_take(self.p,job,0))
    def test_missing_gap_not_invented_start(self):
        self.take(7,'seven');self.take(9,'nine')
        rows=self.map();self.assertEqual(set(rows),{7,8,9});self.assertEqual(rows[8]['state'],'missing')
    def test_audit_uses_exact_prompt_and_candidate_video(self):
        self.take(8,'alpha');self.take(8,'beta',approve=False)
        with patch.dict(s.KEYS,{'gemini':'offline'}),patch.object(s,'native_media_review',return_value={'message':'**Media review:** evidence'}) as mock:
            answer=s.audit_numbered_take(self.p,8,None,[])
        args=mock.call_args.args
        self.assertEqual({p.name for p in args[0]},{'alpha.mp4','beta.mp4'})
        self.assertEqual({x['exact_submitted_prompt'] for x in args[2]['take_audit']['candidates']},{'Exact prompt for alpha','Exact prompt for beta'})
        self.assertEqual(s.take_reviews(self.p)['approved']['8'],'alpha')
        self.assertIn('Recommendation only',answer)
    def test_missing_exact_prompt_no_analysis(self):
        f=self.p/'Media'/'unknown.mp4';f.write_bytes(b'fake')
        s.register_local_take(self.p,4,f.name)
        with patch.dict(s.KEYS,{'gemini':'offline'}),patch.object(s,'native_media_review') as mock:
            self.assertIn('unavailable',s.audit_numbered_take(self.p,4,None,[]))
            mock.assert_not_called()
    def test_status_command_and_audit_are_explicit(self):
        self.assertTrue(s.production_status_request("What's left?"))
        self.assertFalse(s.production_status_request("Generate what is left"))
        self.assertEqual(s.take_audit_number('Audit Clip 8 against the prompt: alpha.mp4'),(8,'alpha.mp4'))
        self.assertIsNone(s.take_audit_number('Generate Clip 8'))
