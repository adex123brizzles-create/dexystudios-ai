"""Recoverable Library deletion regression tests; never call a paid provider."""
import os, tempfile, unittest, json
from pathlib import Path
from unittest.mock import patch
_boot=tempfile.TemporaryDirectory()
os.environ['DEXY_DATA_DIR']=str(Path(_boot.name)/'projects')
import studio_web as s

class MediaTrashTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        path=Path(self.temp.name)
        s.ROOT=path/'projects';s.ROOT.mkdir()
        s.TRASH=path/'trash'
        s.ACTIVE.clear();s.CHAT_ACTIVE.clear()
        self.a=s.project('Film',True);self.b=s.project('Other',True)
        (self.a/'Media'/'same.jpg').write_bytes(b'original A')
        (self.b/'Media'/'same.jpg').write_bytes(b'original B')
        (self.a/'Voices'/'voice.wav').write_bytes(b'voice')
    def tearDown(self):
        self.temp.cleanup()
    def entry(self,p,name,locator=None):
        return dict(project=locator or p.name,project_id=s.project_identity(p),name=name)
    def move(self,items,restore=False):
        return s.move_library_media(dict(confirm=True,items=items),restore)
    def test_bulk_restore_isolation_and_display_name(self):
        s.rename_media(self.a,'same.jpg','Nicole')
        rows=[self.entry(self.a,'same.jpg'),self.entry(self.a,'voice.wav')]
        self.assertEqual(self.move(rows)['count'],2)
        self.assertEqual((self.b/'Media'/'same.jpg').read_bytes(),b'original B')
        self.assertFalse((self.a/'Media'/'same.jpg').exists())
        self.assertFalse((self.a/'Voices'/'voice.wav').exists())
        assets,warnings=s.global_library(s.project_names())
        self.assertEqual([x['project'] for x in assets if x['name']=='same.jpg'],['Other'])
        self.assertTrue(all(x['project_id'] for x in assets))
        trash=s.media_trash_list();self.assertEqual(len(trash),2)
        self.assertEqual(next(x for x in trash if x['name']=='same.jpg')['display_name'],'Nicole.jpg')
        self.assertEqual(self.move(trash,True)['count'],2)
        self.assertEqual((self.a/'Media'/'same.jpg').read_bytes(),b'original A')
        self.assertEqual((self.a/'Voices'/'voice.wav').read_bytes(),b'voice')
        self.assertEqual(s.media_trash_list(),[])
    def test_preflight_invalid_identity_and_confirmation(self):
        first=self.entry(self.a,'same.jpg')
        bad=dict(self.entry(self.b,'same.jpg'),project_id='wrong')
        with self.assertRaises(ValueError):self.move([first,bad])
        with self.assertRaises(ValueError):s.move_library_media(dict(items=[first]))
        self.assertTrue((self.a/'Media'/'same.jpg').exists())
        self.assertTrue((self.b/'Media'/'same.jpg').exists())
    def test_restore_refuses_overwrite(self):
        row=self.entry(self.a,'same.jpg');self.move([row])
        (self.a/'Media'/'same.jpg').write_bytes(b'new')
        with self.assertRaises(ValueError):self.move([row],True)
        self.assertEqual((self.a/'Media'/'same.jpg').read_bytes(),b'new')
        self.assertEqual((self.a/'.media-trash'/'Media'/'same.jpg').read_bytes(),b'original A')
    def test_project_rename_and_archive(self):
        self.move([self.entry(self.a,'same.jpg')])
        renamed=s.project(s.rename_project(self.a,'Renamed'))
        tag=s.trash_project(renamed)
        row=s.media_trash_list()[0]
        self.assertEqual(row['project'],'archive:'+tag)
        self.move([row],True)
        restored=s.project(s.restore_project(tag))
        self.assertEqual((restored/'Media'/'same.jpg').read_bytes(),b'original A')
    def test_generated_output_guard_and_restore(self):
        name='generated_task123_test.mp4';(self.a/'Media'/name).write_bytes(b'clip')
        (self.a/'jobs.jsonl').write_text(json.dumps(dict(task_id='task123',saved=name))+'\n')
        row=self.entry(self.a,name)
        self.move([row]);self.assertEqual(s.records(self.a)['task123']['deleted_output'],name)
        self.move([row],True);self.assertFalse(s.records(self.a)['task123'].get('deleted_output'))
    def test_active_project_refused(self):
        s.ACTIVE[self.a.name]='in-flight'
        try:
            with self.assertRaises(ValueError):self.move([self.entry(self.a,'same.jpg')])
        finally:s.ACTIVE.clear()
        self.assertTrue((self.a/'Media'/'same.jpg').exists())
if __name__=='__main__':unittest.main()
