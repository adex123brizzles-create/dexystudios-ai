"""Read-only, synthetic visual review regressions; no external API calls."""
import json, tempfile, unittest, os
from pathlib import Path
from unittest.mock import patch
from PIL import Image
_tmp=tempfile.TemporaryDirectory()
os.environ['DEXY_DATA_DIR']=str(Path(_tmp.name)/'projects')
import studio_web as s

class VisualFollowupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        path=Path(self.temp.name)
        s.ROOT=path/'projects';s.ROOT.mkdir()
        s.TRASH=path/'trash'
        self.p=s.project('Synthetic Film',True)
        self.cast=self.p/'Media'/'cast-reference.png'
        self.other=self.p/'Media'/'portrait.png'
        for f in [self.cast,self.other]:Image.new('RGB',(90,120),'#a1a1a1').save(f)
        s.remember(self.p,'All Cast Height Reference',[self.cast.name])
        s.remember(self.p,'Character A',[self.other.name])
    def tearDown(self):
        self.temp.cleanup()
    def test_natural_review_and_production_boundaries(self):
        for q in ["Check Dexys height there in relative to other","How tall is he there?","Compare their proportions","Who is taller?","Check her posture there","Review the image"]:
            self.assertTrue(s.explicit_media_review(q),q)
        for q in ['Generate a scene with his height corrected','make it 15 seconds','What height should the character be?','How should he look?','Same references as before, just the prompt changed','What height was specified in the prompt?','Compare the height and create a new scene','Check the camera settings','Hello']:
            self.assertFalse(s.explicit_media_review(q),q)
    def test_saved_aliased_image_selected_from_context(self):
        h=[{'role':'user','text':'Use All Cast Height Reference','attachments':[]},{'role':'assistant','text':'Saved reference noted.'}]
        self.assertEqual(s.visual_context(self.p,'Check Character A height there relative to the others',[],h),[self.cast])
    def test_current_attachment_overrides_history(self):
        h=[{'role':'user','text':'Use All Cast Height Reference','attachments':[]}]
        self.assertEqual(s.visual_context(self.p,'Check the height here',[self.other],h),[self.other])
    def test_exact_filename_overrides_context(self):
        h=[{'role':'user','text':'Use All Cast Height Reference','attachments':[]}]
        self.assertEqual(s.visual_context(self.p,'Check proportions in portrait.png',[],h),[self.other])
    def test_latest_attached_visual_and_unique_height_alias(self):
        h=[{'role':'user','text':'Here','attachments':[self.cast.name]},{'role':'assistant','text':'OK'}]
        self.assertEqual(s.visual_context(self.p,'Who is taller?',[],h),[self.cast])
        self.assertEqual(s.visual_context(self.p,'Compare the heights',[],[]),[self.cast])
        self.assertEqual(s.visual_context(self.p,'Compare height',[],[]),[self.cast])
    def test_numbered_clip_review_resolves_exactly(self):
        video=self.p/'Media'/'Clip 22.mp4'
        video.write_bytes(b'synthetic video stand-in')
        with patch.object(s,'frame_sources',return_value=[video]) as resolve:
            self.assertEqual(s.visual_context(self.p,'How tall is he in Clip 22?',[],[]),[video])
            resolve.assert_called_once()
    def test_actual_image_in_request_even_for_retry(self):
        h=[{'role':'user','text':'The all cast height reference is the one to check','attachments':[]}]
        # Simulate a model erroneously proposing generation; analysis stays read-only.
        with patch.object(s,'director_request',return_value='{"message":"Comparison","action":"video","references":[]}') as call:
            for retry in (False,True):
                plan=s.director_plan(self.p,'Check height there relative to the others',[],h,reply_only=retry)
                self.assertEqual(plan['action'],'chat')
                request=call.call_args.args[0]
                content=request['messages'][1]['content']
                manifest=json.loads(content[0]['text'])['visual_review']
                self.assertEqual([x['name'] for x in manifest['inspected']],[self.cast.name])
                picture=[x for x in content if x['type']=='image_url']
                self.assertEqual(len(picture),1)
                self.assertTrue(picture[0]['image_url']['url'].startswith('data:image/jpeg;base64,'))
    def test_missing_ref_asks_for_saved_asset_without_model_call(self):
        (self.p/'director_memory.json').unlink()
        with patch.object(s,'director_request',side_effect=AssertionError('unexpected model call')):
            result=s.director_plan(self.p,'Check the height there',[],[])
            self.assertIn('identify the image or clip',result['message'])
            self.assertEqual(result['action'],'chat')

if __name__=='__main__':unittest.main()
