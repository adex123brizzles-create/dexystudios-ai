"""Offline regression tests. No provider credentials or real media needed."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine as e
import autofilm

MODEL = 'seedance-2.6'
SCRIPT = """Seedance 2.6
CLIP 1 [NEW] 30 seconds
A boxer enters a crowded arena and turns to face his opponent under the lights.
CLIP 2 [EXTEND] 30 seconds
Continue his movement toward the middle of the ring as the crowd cheers him on."""


class Seedance26(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name) / 'Film'
        (self.project / 'Media').mkdir(parents=True)
        (self.project / 'Voices').mkdir()
        self.clip = self.project / 'Media' / 'source.mp4'
        self.clip.write_bytes(b'local stub')
        with patch.dict(os.environ, DEXY_DATA_DIR=temp.name):
            import studio_web
        self.studio = studio_web
        root = patch.object(studio_web, 'ROOT', Path(temp.name))
        root.start()
        self.addCleanup(root.stop)
        metadata = patch.object(e, 'info', return_value=dict(duration=10, width=1080, height=1920))
        metadata.start()
        self.addCleanup(metadata.stop)

    def test_quality_and_limits(self):
        for res, cost in [('720p', 6.45), ('1080p', 15.87), ('4k', 25.77)]:
            for ratio in ['16:9','9:16']:
                self.assertAlmostEqual(e.validate_video_settings(MODEL,30,res,ratio),cost)
        for seconds, res in [(3,'720p'),(31,'720p'),(10,'480p')]:
            with self.assertRaises(ValueError):
                e.validate_video_settings(MODEL,seconds,res,'16:9')
        with self.assertRaises(ValueError):
            e.validate_video_settings(MODEL,10,'720p','16:9',voices=['voice'])
        with self.assertRaises(ValueError):
            e.extension_estimate(10,30,'480p',MODEL)
        self.assertAlmostEqual(e.extension_estimate(10,30,'720p')[1],5.85)
        self.assertEqual(e.extension_estimate(9.25,10,'720p',MODEL)[0],19.25)

    def test_director_and_edit_pricing(self):
        self.assertEqual(self.studio.requested_seedance('Use Seedance 2.6',None),MODEL)
        self.assertIn('$6.45',self.studio.production_calculator('How much for 30 seconds of Seedance 2.6?')['text'])
        self.assertEqual(self.studio.continuation_quality('continue',MODEL,{'resolution':'480p'}),'720p')
        with patch.object(e,'info',return_value={'duration':5.04}):
            self.assertAlmostEqual(e.video_reference_estimate([self.clip],6,'720p',MODEL,'edit'),10.04*.129)

    def test_proposal_switch_and_scope(self):
        args = dict(action='extend', files=[self.clip.name], text='Continue the boxing scene.',
                    model=MODEL, seconds=30, resolution='1080p', context=10)
        plan = self.studio.manual_plan(self.project,args)
        self.assertEqual((plan['model'],plan['ratio'],plan['estimate']),(MODEL,'9:16',15.9))
        settings = dict(model='seedance-2.5', ratio='9:16', resolution='1080p', seconds=30)
        revised = self.studio.edited_proposal(self.project,plan,{},settings)
        self.assertAlmostEqual(revised['estimate'],14.45)
        self.assertEqual(plan['model'],MODEL)
        with self.assertRaises(ValueError):
            self.studio.manual_plan(self.project.with_name('Film 2'),args)

    def test_sequence_and_autofilm(self):
        args = dict(model=MODEL, resolution='1080p', ratio='16:9', seconds=30,
                    text=SCRIPT,brief=SCRIPT,input_mode='full_script',budget=35)
        job = self.studio.production_prepare(self.project,args)
        self.assertEqual(job['model'],MODEL)
        self.assertAlmostEqual(job['estimated_cap'],31.77)
        auto = autofilm.AutoFilm(self.studio)
        plan = auto.settings(args)
        self.assertEqual(plan['model'],MODEL)
        self.assertAlmostEqual(sum(plan['max_costs']),31.77)
        for change in [dict(model='seedance-2.5'),dict(resolution='480p'),dict(budget=30)]:
            with self.assertRaises(ValueError):
                auto.settings(dict(args,**change))

    def test_upload_and_submission_model(self):
        def fake_api(host,route,key,body):
            self.assertEqual(body['model'],MODEL)
            if route=='/media/uploads':
                return dict(upload_url='https://upload.invalid',media_url='https://media.invalid')
            self.assertEqual(route,'/videos/generations')
            return {'request_id':'demo'}
        image = self.project / 'Media' / 'actor.jpg'
        e.Image.new('RGB',(16,16)).save(image)
        voice = self.project / 'Voices' / 'actor.wav'
        voice.write_bytes(b'local stub')
        with patch.object(e,'api',side_effect=fake_api) as api, patch.object(e.requests,'put') as put, patch.object(e,'voice_duration',return_value=3):
            put.return_value.status_code=200
            e.submit('stub',MODEL,'Opening',30,'1080p','16:9',[image],'reference',[voice])
            self.assertEqual(api.call_args.args[3]['aspect_ratio'],'16:9')
            e.submit('stub',MODEL,'Match frames',4,'4k','9:16',[image,image],'frames')
            frame = api.call_args.args[3]
            self.assertEqual(frame['aspect_ratio'],'adaptive')
            self.assertIn('end_image',frame)
            e.submit('stub',MODEL,'Edit',10,'720p','16:9',[],'edit',video_refs=[self.clip])
            edit = api.call_args.args[3]
            self.assertNotIn('duration',edit)
            self.assertNotIn('aspect_ratio',edit)
            receipt = {}
            e.submit_extension('stub',self.clip,'Continue',30,'1080p',refs=[image],
                               audio_refs=[voice],receipt=receipt,model=MODEL)
            body = api.call_args.args[3]
            self.assertEqual(body['omni_reference_task_type'],'extend')
            self.assertEqual(body['duration'],30)
            self.assertNotIn('aspect_ratio',body)
            self.assertEqual(receipt['model'],MODEL)
            self.assertEqual(receipt['audio_count'],1)


if __name__ == '__main__':
    unittest.main()
