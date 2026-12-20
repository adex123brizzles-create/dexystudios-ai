"""Private, read-only homepage discovery and explicit playlist persistence."""
import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import studio_web as s

class ShowcaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        root=patch.object(s,'ROOT',Path(self.temp.name));root.start();self.addCleanup(root.stop)
    def batch(self,pname,ident,prompts):
        p=s.project(pname,True)
        for n,prompt in enumerate(prompts,1):
            name=f'{ident}-{n}.mp4';(p/'Media'/name).write_bytes(b'fake video')
            s.production_record(p,{'task_id':f'{ident}-{n}','clip_number':n,'saved':name,'production_sequence':ident,'prompt':prompt,'kind':'generation'})
        return p
    def test_select_only_specific_ad_batch_and_dedicated_showcase(self):
        p=self.batch('New project','ads',['perfume advert','sneaker commercial','watch advert','coffee advert'])
        self.batch('Private movie','movie',['film scene']*4)
        self.batch('Homepage Cinematic Showcase','home',['watch','thriller','robot'])
        result=s.homepage_showcase()
        self.assertEqual(len(result['clips']),7)
        self.assertEqual([x['project'] for x in result['clips'][:4]],[p.name]*4)
        self.assertNotIn('Private movie',[x['project'] for x in result['clips']])
    def test_manual_playlist_verification_and_auto_restore(self):
        p=self.batch('New project','ads',['perfume advert','sneaker commercial','watch advert','coffee advert'])
        with self.assertRaises(ValueError):s.save_homepage_showcase({'confirm':True,'clips':[{'project':p.name,'file':'../outside.mp4'}]})
        selected=s.save_homepage_showcase({'confirm':True,'clips':[{'project':p.name,'file':'ads-2.mp4'}]})
        self.assertEqual(selected['selection'],'manual');self.assertEqual(len(selected['clips']),1)
        self.assertEqual(len(s.save_homepage_showcase({'confirm':True,'automatic':True})['clips']),4)
    def test_incomplete_batch_not_displayed(self):
        p=self.batch('New project','ads',['perfume advert','sneaker commercial','watch advert','coffee advert'])
        (p/'Media'/'ads-4.mp4').unlink()
        self.assertEqual(s.homepage_showcase()['clips'],[])

    def test_motion_previews_map_to_exact_saved_prompt_not_clip_order(self):
        p=self.batch('New project','ads',['sneaker commercial','perfume advert','watch advert','coffee advert'])
        q=self.batch('Other project','show',['sports car commercial','supernatural thriller haunted mansion','humanoid robot'])
        self.batch('Private movie','movie',['robot','perfume','car','thriller'])
        result=s.homepage_showcase()
        previews=result['workflow_previews']
        self.assertEqual(previews['product']['file'],'ads-2.mp4')
        self.assertEqual(previews['animate']['file'],'show-3.mp4')
        self.assertEqual(previews['movie']['file'],'show-2.mp4')
        self.assertEqual(previews['shots']['file'],'show-1.mp4')
        self.assertNotIn('ugc',previews)
        self.assertNotIn('Private movie',[x['project'] for x in previews.values()])

    def test_workflow_previews_do_not_guess_ambiguous_prompt(self):
        p=self.batch('Ambiguous','mixed',['perfume advert and sneaker commercial'])
        selected=s.save_homepage_showcase({'confirm':True,'clips':[{'project':p.name,'file':'mixed-1.mp4'}]})
        self.assertEqual(selected['workflow_previews'],{})
