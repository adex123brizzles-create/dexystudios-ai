"""Synthetic production records only; no external API calls or real project data."""
import json, tempfile, unittest, os
from pathlib import Path
from unittest.mock import patch
from http.server import ThreadingHTTPServer
import threading, requests
import studio_web as s
import engine as e

class SubmittedPromptTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.root=Path(self.tmp.name)
        self.previous_root,self.previous_trash=s.ROOT,s.TRASH
        s.ROOT=self.root/'projects';s.ROOT.mkdir();s.TRASH=self.root/'trash'
        self.p=s.project('Synthetic Film',True)
        self.long_prompt='Wide lounge shot. '+('Natural staging and lighting. '*65)+' Alex wears a black suit. Morgan wears beige.'
        self.job('old-extension','extensions.jsonl',20,100,'Old extension',kind='extension')
        self.job('new-generation','jobs.jsonl',21,200,self.long_prompt)
        self.job('imported','jobs.jsonl',22,300,'Clip 22: registered saved video',kind='local_take')
    def tearDown(self):
        s.ROOT,s.TRASH=self.previous_root,self.previous_trash
        self.tmp.cleanup()
    def job(self,tid,journal,number,when,prompt,kind='generation',take=1,production=True):
        name='Clip '+str(number)+('' if take==1 else ' - Take '+str(take))+'.mp4'
        (self.p/'Media'/name).write_bytes(b'synthetic')
        row={'task_id':tid,'kind':kind,'clip_number':number,'submitted_at':when,'saved':name,'prompt':prompt,'model':'seedance-2.5','seconds':15}
        if production and kind!='local_take':row['production']={'prompt':prompt,'submitted_prompt':('Extend forward: ' if kind=='extension' else '')+prompt+'\nReference mapping: @Image 1: sample.png','references':['sample.png']}
        with (self.p/journal).open('a') as f:f.write(json.dumps(row)+'\n')
        return row
    def test_latest_cross_journal_full_exact_prompt(self):
        context=s.production_take_context(self.p,'Hope you specified Alex in black suit',[],[])
        item=context['latest_submitted_take']
        self.assertEqual(item['task_id'],'new-generation')
        self.assertIn(self.long_prompt,item['submitted_prompt'])
        self.assertIn('Alex wears a black suit.',item['submitted_prompt'])
        self.assertEqual(item['references'],['sample.png'])
        self.assertFalse(context['explicit_target'])
    def test_short_followup_receives_full_record_not_short_history(self):
        history=[{'role':'assistant','text':'Earlier unrelated message'}]*30
        with patch.object(s,'director_request',return_value='{"action":"chat","message":"Ready"}') as call:
            s.director_plan(self.p,'Hope you specified its Alex in black suit',[],history)
        request=call.call_args.args[0]
        context=json.loads(request['messages'][1]['content'][0]['text'])
        self.assertIn(self.long_prompt,context['submitted_take_memory']['latest_submitted_take']['submitted_prompt'])
        self.assertIn('A submitted prompt proves only the instruction sent',request['messages'][0]['content'])
    def test_requested_older_take_and_take_number(self):
        self.job('retake','jobs.jsonl',21,400,'Retake prompt',take=2)
        old=s.production_take_context(self.p,'What was sent for Clip 20?',[],[])
        self.assertEqual(old['requested_takes'][0]['task_id'],'old-extension')
        take=s.production_take_context(self.p,'Show the actual prompt used for Clip 21 take 2',[],[])
        self.assertEqual([x['task_id'] for x in take['requested_takes']],['retake'])
        self.assertTrue(take['latest_submitted_take']['in_requested_takes'])
    def test_recall_read_only_and_distinguishes_multiple_takes(self):
        self.job('retake','jobs.jsonl',21,400,'Retake prompt',take=2)
        result=s.submitted_prompt_recall(self.p,'Show me the exact prompt submitted for Clip 21 take 2',[],[])
        self.assertIn('Retake prompt',result['text'])
        self.assertNotIn(self.long_prompt,result['text'])
        self.assertFalse(s.ACTIVE)
        result=s.submitted_prompt_recall(self.p,'Show the actual prompt used for Clip 21',[],[])
        self.assertIn('multiple matching takes',result['text'])
        missing=s.submitted_prompt_recall(self.p,'Show the actual prompt used for Clip 99',[],[])
        self.assertIn('could not find',missing['text'])
        self.assertIsNone(s.submitted_prompt_recall(self.p,'Give me Clip 21 prompt again',[],[]))
        self.assertIsNone(s.submitted_prompt_recall(self.p,'Show the actual prompt but change the outfit',[],[]))
    def test_legacy_and_import_not_claimed_exact(self):
        self.job('legacy','jobs.jsonl',19,50,'Legacy original scene text',production=False)
        ctx=s.production_take_context(self.p,'Clip 19',[],[])
        self.assertNotIn('submitted_prompt',ctx['requested_takes'][0])
        self.assertIn('not verified',ctx['requested_takes'][0]['prompt_evidence'])
        item=s.production_take_context(self.p,'Clip 22',[],[])['requested_takes'][0]
        self.assertIn('no submitted generation prompt',item['prompt_evidence'])
    def test_local_recall_http_no_model_or_paid_generation(self):
        server=ThreadingHTTPServer(('127.0.0.1',0),s.Handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with patch.object(s,'director_request',side_effect=AssertionError('unexpected model call')),patch.object(s,'start_director',side_effect=AssertionError('unexpected generation')):
                r=requests.post(f'http://127.0.0.1:{server.server_port}/studio-api/chat',headers={'X-Dexy-Request':'1'},json={'project':'Synthetic Film','text':'Show me the exact prompt submitted for the latest generation','mode':'director','files':[]},timeout=5)
                self.assertEqual(r.status_code,200,r.text)
                self.assertIn(self.long_prompt,r.json()['chat_reply']['text'])
                self.assertEqual(e.read_chat(self.p)[-1]['submitted_prompt_recalled'],'new-generation')
        finally:server.shutdown();server.server_close()
    def test_direct_extension_legacy_prefix_reconstructed(self):
        row={'task_id':'direct-extension','kind':'extension','clip_number':24,'submitted_at':500,'prompt':'Original text','direction':'forward','production':{'prompt':'Original text','submitted_prompt':'Original text','references':[]}}
        with (self.p/'extensions.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
        item=s.production_take_context(self.p,'What was the submitted prompt?',[],[])['latest_submitted_take']
        self.assertEqual(item['submitted_prompt'],'Extend forward: Original text')

if __name__=='__main__':unittest.main()
