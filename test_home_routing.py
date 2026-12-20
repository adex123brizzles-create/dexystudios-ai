"""Fresh project identities must be allocated without touching existing media/chat."""
import os, tempfile, unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

os.environ.setdefault('DEXY_DATA_DIR', tempfile.mkdtemp(prefix='dexy-home-tests-'))
import studio_web as s

class HomeRoutingTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        root=patch.object(s,'ROOT',self.root);root.start();self.addCleanup(root.stop)

    def test_existing_project_is_never_reused(self):
        old=s.project('Hi',True)
        original=old/'Media'/'original.mp4';original.write_bytes(b'old media')
        chat=old/'chat.json';chat.write_text('old conversation')
        fresh=s.fresh_project('Hi')
        self.assertEqual(fresh.name,'Hi 2')
        self.assertEqual(s.fresh_project('Hi').name,'Hi 3')
        self.assertEqual(original.read_bytes(),b'old media')
        self.assertEqual(chat.read_text(),'old conversation')
        self.assertTrue((fresh/'Media').is_dir())
        self.assertTrue((fresh/'Voices').is_dir())
        self.assertFalse((fresh/'chat.json').exists())

    def test_concurrent_new_projects_have_distinct_names(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            paths=list(pool.map(s.fresh_project,['Same title']*12))
        self.assertEqual(len(set(paths)),12)
        self.assertEqual(len(s.project_names()),12)

    def test_long_names_and_existing_non_directory(self):
        title='x'*70
        (self.root/title).write_text('must not change')
        new=s.fresh_project(title)
        self.assertEqual(len(new.name),70)
        self.assertTrue(new.name.endswith(' 2'))
        self.assertEqual((self.root/title).read_text(),'must not change')
        with self.assertRaises(ValueError):s.fresh_project('../bad')
