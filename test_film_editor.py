import json,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch,Mock
import film_editor as f

def response(dialogue=(),findings=()):
    return {'summary':'Story evidence','dialogue':list(dialogue),'findings':list(findings),'audio_notes':'speech','continuity':'same room'}
def words(a,b,uncertain=False):
    return {'start':a,'end':b,'speaker':'A','text':'hello','uncertain':uncertain}
def cut(a,b,kind='pause'):
    return {'start':a,'end':b,'kind':kind,'action':'trim','note':'held reaction'}
class FilmEditorTests(unittest.TestCase):
    def test_complete_two_hours(self):
        for d in (1,90,90.01,3600,7200):
            rows=f.chapters(d);self.assertEqual(rows[0]['start'],0);self.assertAlmostEqual(rows[-1]['end'],d)
            self.assertTrue(all(x['end']==y['start'] for x,y in zip(rows,rows[1:])))
            self.assertTrue(all(c['media_end']-c['media_start']<=94 for c in rows))
        for d in (0,7201,float('nan')):self.assertRaises(ValueError,f.chapters,d)
    def test_overlap_absolute_times(self):
        ch=f.chapters(180)[1];r=f.validate_review(response([words(5,6)],[cut(9,11),cut(0,1),cut(5,8)]),ch,True,'hello')
        self.assertEqual(r['dialogue'][0]['start'],93)
        self.assertEqual(len(r['findings']),2)
        self.assertEqual(r['findings'][0]['action'],'trim')
        self.assertEqual(r['findings'][1]['action'],'review')
    def test_malformed_and_uncertain(self):
        ch=f.chapters(90)[0]
        self.assertRaises(ValueError,f.validate_review,response([words(-1,2)]),ch,True,'hello')
        self.assertRaises(ValueError,f.validate_review,response(),ch,True,'hello')
        r=f.validate_review(response([words(5,6,True)],[cut(6.7,8),cut(9,10,'camera')]),ch,True,'hello')
        self.assertTrue(all(x['action']=='review' for x in r['findings']))
    def test_plan_protects_speech_and_overlap(self):
        j={'state':'done','duration':90,'reviews':[{'findings':[dict(cut(8,10),id='1'),dict(cut(9,12),id='2'),dict(cut(15,17),id='3'),dict(cut(40,45),id='4',action='review')],'dialogue':[words(16,18)]}]}
        p=f.edit_plan(j,['1']);self.assertEqual(p['keep'],[(0.,8),(10,90)]);self.assertEqual(p['duration'],88)
        for ids in (['1','2'],['3'],['4'],['1','1'],[]):self.assertRaises(ValueError,f.edit_plan,j,ids)
        j['state']='running';self.assertRaises(ValueError,f.edit_plan,j,['1'])
    def test_alternate_keeps_audio_time(self):
        j={'state':'done','duration':90,'reviews':[{'findings':[dict(cut(8,10),id='1'),dict(cut(15,18,'camera'),id='2',action='review')],'dialogue':[words(15,18)]}]}
        p=f.edit_plan(j,['1'],[{'id':'2','picture_start':50}])
        self.assertEqual(p['duration'],88)
        self.assertIn({'start':15,'end':18,'picture_start':50.},p['pieces'])
        self.assertRaises(ValueError,f.edit_plan,j,[],[{'id':'2','picture_start':89}])
        self.assertRaises(ValueError,f.edit_plan,j,['1'],[{'id':'1','picture_start':50}])
    def test_quiet_measure(self):
        self.assertEqual(f.quiet_intervals('silence_start: 1.2\nsilence_end: 2.3\nsilence_start: 5',10,20),[(11.2,12.3),(15,20)])
    def test_resume_reuses_completed_transcription_and_review(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);src=p/'movie.mp4';src.write_bytes(b'film')
            s=Mock();s.project_identity.return_value='id';s.target.return_value=src;s.ACTIVE={};s.CHAT_ACTIVE=set();s.LOCK=threading.RLock();s.MEDIA_REVIEW_LOCK=threading.Lock();s.KEYS={'ai':'fake','gemini':'fake'};s.GEMINI_MEDIA_MODEL='gemini-test';s.e.VIDEO={'.mp4'};s.e.info.return_value={'duration':90,'audio':True}
            editor=f.FilmEditor(s)
            job={**editor.preview(p,src.name),'id':'a'*32,'project_id':'id','state':'running','focus':'','script':'','transcripts':{'0':'hello'},'reviews':[],'in_flight':{'chapter':1,'stage':'review'},'cancel_requested':False}
            editor.write(p,job);self.assertEqual(editor.status(p,job['id'])['state'],'uncertain')
            self.assertRaises(ValueError,editor.resume,p,{'request_id':job['id'],'confirm':True})
            with patch.object(editor,'launch',side_effect=lambda p,j,w:j) as launch:
                j=editor.resume(p,{'request_id':job['id'],'confirm':True,'accept_uncertain':True})
                self.assertEqual(j['transcripts'],{'0':'hello'});self.assertIsNone(j['in_flight']);self.assertEqual(j['state'],'running')
            src.write_bytes(b'changed source');self.assertFalse(editor.status(p,job['id'])['source_current'])
    def test_worker_saves_two_stages(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);src=p/'movie.mp4';src.write_bytes(b'film')
            s=Mock();s.project_identity.return_value='id';s.target.return_value=src;s.ACTIVE={};s.CHAT_ACTIVE=set();s.LOCK=threading.RLock();s.MEDIA_REVIEW_LOCK=threading.Lock();s.KEYS={'ai':'fake','gemini':'fake'};s.GEMINI_MEDIA_MODEL='gemini-test';s.e.VIDEO={'.mp4'};s.e.info.return_value={'duration':10,'audio':True}
            s.e.ff.return_value.stderr=b'silence_start: 4\nsilence_end: 6'
            editor=f.FilmEditor(s)
            job={**editor.preview(p,src.name),'id':'d'*32,'project_id':'id','state':'running','focus':'','script':'','transcripts':{},'reviews':[],'in_flight':None,'cancel_requested':False}
            editor.write(p,job);s.ACTIVE[p.name]='film-editor:'+job['id']
            with patch.object(editor,'transcription',return_value='hello') as tr,patch.object(editor,'analysis',return_value=f.validate_review(response([words(1,2)],[cut(4,5)]),job['chapters'][0],True,'hello')) as review:
                editor.worker(p,job['id'])
                self.assertEqual(tr.call_count,1);self.assertEqual(review.call_count,1)
            r=editor.read(p,job['id']);self.assertEqual(r['state'],'done');self.assertEqual(r['transcripts']['0'],'hello');self.assertTrue(r['reviews'][0]['findings'][0]['quiet_confirmed'])
    def test_provider_not_called_without_confirmation(self):
        with tempfile.TemporaryDirectory() as td:
            s=Mock();editor=f.FilmEditor(s)
            self.assertRaises(ValueError,editor.start,Path(td),{'request_id':'b'*32})
            self.assertFalse(s.e.requests.post.called)

if __name__=='__main__':unittest.main()
