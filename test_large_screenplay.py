"""Offline large-screenplay regression tests: no provider calls, no media renders."""
import hashlib, json, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('DEXY_DATA_DIR',tempfile.mkdtemp(prefix='dexy-large-screenplay-'))
import autofilm as af
import studio_web as s

def screenplay(first,count,chars=1200):
    return ('TITLE: Long Film\nSTARTING CLIP: '+str(first)+'\nFINAL CLIP: '+str(first+count-1)+'\nTOTAL NEW CLIPS: '+str(count)+'\nDexy: No earrings. Preserve face and wardrobe.\n\n'+
            '\n\n'.join(f'CLIP {i} [NEW] — 30 seconds\nDexy walks through a new setting. Exact scene {i}. '+('Cinematic action and direction. '*(chars//32)) for i in range(first,first+count)))

class LargeScreenplayTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=patch.object(s,'ROOT',Path(self.temp.name));self.root.start();self.addCleanup(self.root.stop)
        self.keys=patch.dict(s.KEYS,{'argo':'offline-test','ai':'','gemini':''});self.keys.start();self.addCleanup(self.keys.stop)
        self.p=s.project('Long Film',True);self.other=s.project('Other Film',True)
        s.ACTIVE.clear();s.CHAT_ACTIVE.clear()
        self.af=af.AutoFilm(s,poll_delay=0)
        self.payload=dict(input_mode='full_script',model='seedance-2.5',resolution='720p',ratio='16:9',default_clip_seconds=30,budget=10000,confirm=True)

    def test_exact_200_clip_draft_is_persistent_and_project_isolated(self):
        raw='\n'+screenplay(1,200,2200)+'\n'
        r=af.save_screenplay_draft(self.p,raw,[])
        self.assertGreater(len(raw),350000)
        self.assertEqual(r['clip_count'],200)
        self.assertEqual(r['id'],hashlib.sha256(raw.encode()).hexdigest())
        self.assertEqual(af.read_screenplay_draft(self.p)['text'],raw)
        self.assertIsNone(af.read_screenplay_draft(self.other))
        with self.assertRaises(ValueError):af.read_screenplay_draft(self.other,r['id'])
        changed=screenplay(1,100)
        af.save_screenplay_draft(self.p,changed,[])
        self.assertEqual(af.read_screenplay_draft(self.p,r['id'])['text'],raw)
        plan=self.af.settings(dict(self.payload,brief=raw))
        self.assertEqual(plan['brief'],raw)
        self.assertEqual(plan['duration'],6000)
        self.assertEqual(len(plan['script_sections']),200)

    def test_declared_count_missing_duplicate_and_over_limit_rejected(self):
        raw=screenplay(1,100)
        for malformed in (raw.replace('CLIP 72 [NEW]','CLIP 71 [NEW]'),raw[:raw.index('CLIP 99 [NEW]')],screenplay(1,201)):
            with self.assertRaises(ValueError):self.af.settings(dict(self.payload,brief=malformed))
        self.assertIsNone(self.af.read(self.p))

    def test_exact_continuation_numbering_30_through_129(self):
        raw=screenplay(30,100)
        plan=self.af.settings(dict(self.payload,brief=raw,continue_project=True))
        self.assertEqual(plan['clip_start'],30)
        self.assertEqual([x['number']+29 for x in plan['script_sections']],list(range(30,130)))
        self.assertEqual(plan['duration'],3000)

    def test_director_ingestion_avoids_ai_and_preserves_every_character(self):
        raw=screenplay(30,100)
        b={'mode':'director','text':raw,'files':[]}
        self.assertTrue(s.long_screenplay_submission(b))
        self.assertEqual(s.validate_chat_message(b)[0],raw)
        run={}
        with patch.object(s,'director_plan',side_effect=AssertionError('Paid planner called')),patch.object(s,'director_auto_plan',side_effect=AssertionError('Paid planner called')):
            s.Handler.handle_chat(s.DetachedChat(run),self.p,b)
        self.assertTrue(run['result']['ok'])
        self.assertEqual(af.read_screenplay_draft(self.p)['text'],raw)
        self.assertIsNone(self.af.read(self.p))

    def test_start_retry_is_idempotent(self):
        raw=screenplay(1,100)
        b=dict(self.payload,brief=raw,request_id='1'*32)
        with patch.object(self.af,'start') as start:
            original=self.af.begin(self.p,b)
            again=self.af.begin(self.p,b)
            self.assertEqual(original['id'],again['id'])
            self.assertEqual(start.call_count,1)
            with self.assertRaisesRegex(ValueError,'different settings'):self.af.begin(self.p,dict(b,budget=9999))

    def test_cast_batches_resume_without_repeating_completed_batches(self):
        raw=screenplay(1,200,2200)
        with patch.object(self.af,'start'):j=self.af.begin(self.p,dict(self.payload,brief=raw))
        calls=[]
        def extract(p,job,system,payload,**kwargs):
            numbers=[x['number'] for x in payload['clips']]
            self.assertLessEqual(len(numbers),af.CAST_BATCH_CLIPS)
            self.assertLessEqual(sum(len(x['text']) for x in payload['clips']),af.CAST_BATCH_CHARS)
            calls.append(numbers)
            if len(calls)==3:raise RuntimeError('Simulated interruption before next checkpoint')
            return {'numbers':numbers,'evidence':'Dexy: preserve exact face and wardrobe.'}
        with patch.object(self.af,'text',side_effect=extract):
            with self.assertRaises(RuntimeError):self.af.cast_index_context(self.p,j)
        j=self.af.read(self.p);self.assertEqual(len(j['cast_index_batches']),2)
        completed=[n for batch in calls[:2] for n in batch]
        resumed=[]
        def extract2(p,job,system,payload,**kwargs):
            numbers=[x['number'] for x in payload['clips']];resumed.extend(numbers)
            return {'numbers':numbers,'evidence':'Dexy: preserve exact face and wardrobe.'}
        with patch.object(self.af,'text',side_effect=extract2):
            context=self.af.cast_index_context(self.p,j)
        self.assertEqual(completed+resumed,list(range(1,201)))
        self.assertNotIn('clips',context)
        self.assertEqual(self.af.read(self.p)['brief'],raw)
        self.assertEqual(j['spent_estimate'],0)

    def test_200_clip_scene_queue_survives_reload_without_duplicate_or_rewrite(self):
        raw=screenplay(1,200,600)
        with patch.object(self.af,'start'):j=self.af.begin(self.p,dict(self.payload,brief=raw))
        j.update(phase='scripts',assets=[],visual_style='Exact screenplay',script_metadata_disabled=True)
        self.af.save(self.p,j,False)
        with patch.object(self.af,'text',side_effect=AssertionError('Paid scene analysis was called')):
            for i in range(3):self.af.index_full_script(self.p,j)
            self.assertEqual(len(j['scenes']),6)
            j=self.af.read(self.p) # simulated restart
            while j['phase']=='scripts':self.af.index_full_script(self.p,j)
        self.assertEqual(j['phase'],'references')
        self.assertEqual([r['number'] for r in j['scenes']],list(range(1,201)))
        self.assertEqual([r['prompt'] for r in j['scenes']],[r['text'] for r in j['script_sections']])
        self.assertEqual(j['spent_estimate'],0)
        self.assertIsNone(j['inflight'])

if __name__=='__main__':unittest.main()
