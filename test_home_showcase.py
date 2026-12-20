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
