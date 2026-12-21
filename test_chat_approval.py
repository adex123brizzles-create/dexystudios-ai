"""Offline regression checks for Director's typed approval of visible reviews."""
import os
import tempfile
import time
import unittest
from unittest.mock import patch, Mock
os.environ.setdefault('DEXY_DATA_DIR',tempfile.mkdtemp(prefix='dexy-approval-'))
import studio_web as s

class TypedApprovalTests(unittest.TestCase):
    def setUp(self):
        self.p=s.project(self.id().split('.')[-1][:65],create=True)
        s.e.save_chat(self.p,[])
        self.addCleanup(s.PENDING.clear)

    def review(self,token='review-current',plan=None,names=None):
        s.PENDING[token]=(self.p.name,plan or {'action':'join_copy','approved_range':[1,2]},names or ['Clip 1.mp4','Clip 2.mp4'],time.time())
        s.append(self.p,{'role':'assistant','text':'Review assembly','approval':token})
        return token

    def request(self,token,typed='Approve',**extra):
        handler=Mock()
        handler.path='/studio-api/action'
        handler.jsonbody.return_value={'project':self.p.name,'token':token,'approve':True,'approval_text':typed,**extra}
        s.Handler.do_POST(handler)
        return handler.reply.call_args.args

    def test_exact_affirmations_only(self):
        token=self.review()
        for text in ['Approve','I approve.','approved','Please approve','Approve please!']:
            self.assertEqual(s.typed_approval(self.p,{'token':token,'approval_text':text})['text'],text)
        for text in ['Do not approve','Should I approve?','Approve if it is free','Approve Clip 1','yes','Approve and stitch']:
            with self.assertRaises(ValueError):
                s.typed_approval(self.p,{'token':token,'approval_text':text})

    def test_assembly_uses_exact_reviewed_takes_and_no_provider(self):
        token=self.review()
        selected=['Clip 1.mp4','Clip 2.mp4']
        with patch.object(s,'approved_selection',return_value=(selected,[])),patch.object(s.e,'chat_execute',return_value=[self.p/'Media'/'joined.mp4']) as join,patch.object(s,'start_director') as paid:
            self.assertEqual(self.request(token)[0],{'ok':True})
            join.assert_called_once_with({'action':'join_copy','approved_range':[1,2]},selected,self.p/'Media',self.p/'Voices')
            paid.assert_not_called()
            self.assertNotIn(token,s.PENDING)
            self.assertEqual(s.e.read_chat(self.p)[-2]['text'],'Approve')
            self.assertEqual(s.e.read_chat(self.p)[-1]['assembly_sources'],selected)
            self.assertEqual(self.request(token)[1],400)
            self.assertEqual(join.call_count,1)

    def test_changed_approved_takes_block_stitch(self):
        token=self.review()
        with patch.object(s,'approved_selection',return_value=(['Clip 1 Take 2.mp4','Clip 2.mp4'],[])),patch.object(s.e,'chat_execute') as join:
            self.assertEqual(self.request(token)[1],400)
            join.assert_not_called()
            self.assertIn(token,s.PENDING)

    def test_old_review_and_negative_phrase_do_not_execute(self):
        old=self.review('old')
        new=self.review('new')
        with patch.object(s.e,'chat_execute') as join:
            self.assertEqual(self.request(old)[1],400)
            self.assertEqual(self.request(new,'Do not approve')[1],400)
            self.assertEqual(self.request(new,approve=False)[1],400)
            join.assert_not_called()

    def test_automation_approval_matches_current_proposal(self):
        s.append(self.p,{'role':'assistant','text':'Cost review','director_auto_proposal':{'id':'sequence'}})
        self.assertEqual(s.typed_approval(self.p,{'approval_text':'I approve'},'sequence')['role'],'user')
        with self.assertRaises(ValueError):
            s.typed_approval(self.p,{'approval_text':'Approve'},'old-sequence')

    def test_existing_button_approval_unchanged(self):
        self.assertIsNone(s.typed_approval(self.p,{}))

if __name__=='__main__':unittest.main()
