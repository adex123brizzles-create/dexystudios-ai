"""Offline-only tests of proposal reference controls: no provider calls."""
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import studio_web as s
import engine as e

class ProposalReferences(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        self.p=Path(d.name)/'Film'
        (self.p/'Media').mkdir(parents=True)
        for n in ('face.png','body.png','other.png'):(self.p/'Media'/n).write_bytes(b'synthetic')
        self.plan=dict(action='video',model='seedance-2.5',seconds=10,resolution='720p',ratio='9:16',input_mode='reference',references=['face.png'],images=[],prompt='Clip 24. @Image1 is the face.',clip_number=24)
        self.no_paid=patch.object(e,'submit',side_effect=AssertionError('Paid generation forbidden'))
        self.no_paid.start();self.addCleanup(self.no_paid.stop)
    def test_add_and_remove_without_altering_historical_record(self):
        updated=s.add_proposal_references(self.p,self.plan,{'files':['body.png','other.png']})
        self.assertEqual(updated['references'],['face.png','body.png','other.png'])
        self.assertEqual(updated['clip_number'],24)
        self.assertEqual(self.plan['references'],['face.png'])
        removed=s.remove_proposal_reference(self.p,updated,{'file':'face.png','label':'@Image 1','kind':'image'})
        self.assertEqual(removed['references'],['body.png','other.png'])
        self.assertEqual(updated['references'],['face.png','body.png','other.png'])
    def test_add_before_planned_image_remaps_existing_prompt_token(self):
        plan=dict(self.plan,prompt='Clip 24. @Image1 face; @Image2 planned image.',images=[{'name':'Planned costume','prompt':'A costume','references':[]}])
        updated=s.add_proposal_references(self.p,plan,{'files':['body.png']})
        self.assertIn('@Image 3 planned image',updated['prompt'])
        self.assertEqual(updated['references'],['face.png','body.png'])
    def test_historical_copy_uses_current_project_and_clip_number(self):
        item={'role':'assistant','proposal':self.plan}
        result=s.copy_proposal_for_edit(self.p,[item],{'index':0})
        self.assertEqual(result['clip_number'],24)
        self.assertEqual(result['references'],['face.png'])
        edited=s.add_proposal_references(self.p,result,{'files':['body.png']})
        self.assertEqual(edited['references'],['face.png','body.png'])
        self.assertEqual(item['proposal']['references'],['face.png'])
        with self.assertRaises(ValueError):s.copy_proposal_for_edit(self.p,[item],{'index':5})
    def test_reject_duplicate_missing_and_frame_additions(self):
        for names in (['face.png'],['missing.png'],['../body.png']):
            with self.assertRaises(ValueError):s.add_proposal_references(self.p,self.plan,{'files':names})
        with self.assertRaises(ValueError):s.add_proposal_references(self.p,dict(self.plan,input_mode='first'),{'files':['body.png']})
    def test_image_proposal_adds_to_image_request(self):
        plan=dict(action='image',image_model='gpt-image-2',image_ratio='16:9',references=['face.png'],images=[{'name':'Sheet','prompt':'Generate character sheet','references':['face.png']}],prompt='Generate character sheet')
        result=s.add_proposal_references(self.p,plan,{'files':['body.png']})
        self.assertEqual(result['images'][0]['references'],['face.png','body.png'])
        self.assertEqual(plan['images'][0]['references'],['face.png'])

if __name__=='__main__':unittest.main()
