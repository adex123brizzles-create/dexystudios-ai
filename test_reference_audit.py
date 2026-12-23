"""Offline-only regression coverage for reference audit and operator locks."""
import tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import engine as e
import studio_web as s
import autofilm as af

class ReferenceAudit(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.p=Path(temp.name)/'Film';(self.p/'Media').mkdir(parents=True)
        for n in ('face.png','body.png','old.png','replacement.png'):
            (self.p/'Media'/n).write_bytes(b'synthetic')
    def lock(self):
        return s.save_physique_lock(self.p,dict(alias='Dexy',face='face.png',body='body.png',physique='5 ft 7, lean natural build'))
    def test_receipt_records_actual_files_and_prompt(self):
        with patch.object(e,'argo_upload',return_value={'url':'mock'}),patch.object(e,'api',return_value={'request_id':'job24'}) as api:
            receipt={}
            e.submit('fake','seedance-2.5','Exact scene prompt',10,'720p','16:9',[self.p/'Media'/'face.png',self.p/'Media'/'body.png'],'reference',receipt=receipt)
            self.assertEqual(receipt['reference_files']['images'],['face.png','body.png'])
            self.assertEqual(receipt['submitted_prompt'],api.call_args.args[3]['prompt'])
            self.assertEqual(receipt['image_count'],2)
    def test_lock_persists_only_in_project(self):
        self.lock()
        self.assertEqual(s.physique_locks(self.p)['Dexy']['body'],'body.png')
        self.assertEqual(s.physique_locks(self.p.with_name('Other')), {})
        refs,prompt=s.apply_physique_locks(self.p,'Dexy hospital scene',['old.png'],'Original prompt')
        self.assertEqual(refs,['old.png','face.png','body.png'])
        self.assertIn('@Image3 is the authoritative body reference',prompt)
        self.assertIn('5 ft 7',prompt)
        refs,prompt=s.apply_physique_locks(self.p,'Jasmine alone',[],'Original prompt')
        self.assertEqual(refs,[])
        with self.assertRaises(ValueError):s.save_physique_lock(self.p,dict(alias='Dexy',face='face.png',body='../body.png',physique='lean'))
    def test_autofilm_uses_locked_masters_and_clip_override(self):
        self.lock()
        a=dict(id='A1',name='Dexy',kind='character',appearance='wrong body',originals=['old.png'],sheet='old.png',use_sheet=True,voices=[])
        j=dict(assets=[a],model='seedance-2.5',resolution='720p',ratio='16:9')
        row=dict(cast_assets=['A1'],seconds=10)
        auto=af.AutoFilm(s)
        with patch.object(auto,'speaker_ids',return_value=[]):
            imgs,voices,mapping,_,_=auto.render_refs(self.p,j,row)
            self.assertEqual(imgs,['face.png','body.png']);self.assertIn('MASTER BODY: @Image2',mapping[0])
            row['reference_overrides']={'A1':dict(face='face.png',body='replacement.png',physique='corrected body')}
            imgs,_,mapping,_,_=auto.render_refs(self.p,j,row)
            self.assertEqual(imgs,['face.png','replacement.png']);self.assertIn('corrected body',mapping[0])
            self.assertEqual(s.physique_locks(self.p)['Dexy']['body'],'body.png')
    def test_director_replacement_no_render(self):
        plan=dict(action='video',model='seedance-2.5',seconds=10,resolution='720p',ratio='16:9',input_mode='reference',references=['face.png','old.png'],images=[],prompt='Dexy @Image2 body')
        with patch.object(e,'submit',side_effect=AssertionError('Paid request forbidden')):
            result=s.replace_proposal_reference(self.p,plan,dict(label='@Image 2',file='old.png',replacement='body.png'))
        self.assertEqual(result['references'],['face.png','body.png'])
        self.assertEqual(plan['references'],['face.png','old.png'])
        self.assertIn('@Image2',result['prompt'])
    def test_clip_override_saved_without_worker(self):
        a=dict(id='A1',kind='character',name='Dexy')
        row=dict(cast_assets=['A1'],takes=[dict(task_id='historic')])
        auto=af.AutoFilm(s)
        j=dict(id='job',state='paused',inflight=None,assets=[a],scenes=[row],clip_start=24)
        af.atomic(auto.path(self.p),j)
        with patch.object(auto,'start',side_effect=AssertionError('No worker')):
            result=auto.action(self.p,'set-clip-reference',dict(id='job',number=1,asset_id='A1',face='face.png',body='body.png',physique='lean'))
        self.assertEqual(result['scenes'][0]['takes'],[dict(task_id='historic')])
        self.assertEqual(result['scenes'][0]['reference_overrides']['A1']['body'],'body.png')
        self.assertIn('Clip 24',result['message'])
if __name__=='__main__':unittest.main()
