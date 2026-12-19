import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import autopublisher as ap

class AutoPublisherTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.files=self.root/'originals';self.files.mkdir()
        self.assets=[{'project':'My Movie','name':f'Episode {n}.mp4'} for n in (1,2)]
        self.pub=ap.Publisher(self.root/'jobs',lambda:self.assets,lambda p,n:self.files/n)
    def tearDown(self):
        self.temp.cleanup()
    def clip(self,name,size='160x90',audio=True):
        p=self.files/name
        cmd=['ffmpeg','-v','error','-y','-f','lavfi','-i','color=red:s='+size+':r=30']
        if audio:cmd+=['-f','lavfi','-i','sine=frequency=440:sample_rate=48000']
        ap.run(cmd+['-t','1','-c:v','libx264','-pix_fmt','yuv420p','-threads','1']+(['-c:a','aac'] if audio else [])+[str(p)])
        return p
    def wait(self, ident):
        for _ in range(400):
            j=self.pub.read(self.pub.folder(ident))
            if ident not in self.pub.active:return j
            time.sleep(.025)
        self.fail('Background job did not finish')
    def test_library_discovery_and_approval(self):
        j=self.pub.scan('My Movie',False)
        self.assertEqual([x['number'] for x in j['candidates']],[1,2])
        for selection in ([{'index':0,'number':1},{'index':1,'number':3}],[{'index':0,'number':1},{'index':0,'number':2}]):
            with self.assertRaises(ValueError):self.pub.action('assemble',{'id':j['id'],'selection':selection,'expected_count':2,'confirm':True})
        with self.assertRaises(ValueError):self.pub.action('publish',{'id':j['id'],'confirm':True})
    def test_actual_ffmpeg_and_private_approval(self):
        paths=[self.clip(a['name']) for a in self.assets]
        hashes=[p.read_bytes() for p in paths]
        j=self.pub.scan('My Movie',False); ident=j['id']
        self.pub.action('assemble',{'id':ident,'selection':[{'index':1,'number':2},{'index':0,'number':1}],'expected_count':2,'confirm':True})
        j=self.wait(ident);self.assertEqual(j['state'],'ready',j)
        self.assertIn('stream copy',j['quality']); self.assertAlmostEqual(j['duration'],2,places=1)
        self.assertTrue((self.pub.folder(ident)/'thumbnail.jpg').is_file())
        self.assertEqual([p.read_bytes() for p in paths],hashes)
        with self.assertRaises(ValueError):self.pub.action('publish',{'id':ident,'confirm':True})
        upload=dict(id=ident,confirm=True,kids=False,synthetic=True,**j['metadata'])
        def fake_upload(*args):
            args[-1]('test-video');return 'test-video'
        with patch.object(ap,'upload_private',side_effect=fake_upload),patch.object(ap,'set_thumbnail') as thumb,patch.object(ap,'publish') as publish:
            self.pub.action('upload',upload);j=self.wait(ident)
            self.assertEqual(j['state'],'private');thumb.assert_called_once();publish.assert_not_called()
            for body in ({'id':ident,'confirm':False,'youtube_id':'test-video'},{'id':ident,'confirm':True,'youtube_id':'wrong'}):
                with self.assertRaises(ValueError):self.pub.action('publish',body)
            self.pub.action('publish',{'id':ident,'confirm':True,'youtube_id':'test-video'})
            self.assertEqual(self.wait(ident)['state'],'published');publish.assert_called_once_with('test-video')
    def test_mixed_formats(self):
        self.clip('Episode 1.mp4');self.clip('Episode 2.mp4','90x160',False)
        j=self.pub.scan('My Movie',False);ident=j['id']
        self.pub.action('assemble',{'id':ident,'selection':[{'index':0,'number':1},{'index':1,'number':2}],'expected_count':2,'confirm':True})
        j=self.wait(ident);self.assertEqual(j['state'],'ready',j);self.assertIn('normalization',j['quality'])
        v,a,d=ap.probe(self.pub.folder(ident)/'movie.mp4')
        self.assertEqual((v['width'],v['height']),(160,90));self.assertIsNotNone(a);self.assertAlmostEqual(d,2,delta=.2)
    def test_facebook_own_page_reels_and_posts(self):
        with patch.dict(os.environ,{'DEXY_FB_PAGE_ID':'123','DEXY_FB_PAGE_TOKEN':'test','DEXY_FB_GRAPH_VERSION':'v27.0'}),patch.object(ap,'graph',side_effect=[{'data':[{'message':'My Movie episode 1','attachments':{'data':[{'target':{'id':'200'},'type':'video_inline'}]}}]},{'data':[{'id':'201','description':'My Movie episode 2'}]}]):
            j=self.pub.scan('My Movie',True)
            self.assertEqual([x['id'] for x in j['candidates'] if x['source']=='facebook'],['200','201'])
        with patch.dict(os.environ,{'DEXY_FB_PAGE_ID':'123'}),patch.object(ap,'graph',return_value={'id':'200','from':{'id':'456'},'source':'https://example.com/evil'}):
            with self.assertRaises(ValueError):ap.download_video('200',self.root/'bad.mp4')
    def test_reel_caption_preserved_when_duplicate_post_has_no_caption(self):
        with patch.dict(os.environ,{'DEXY_FB_PAGE_ID':'123','DEXY_FB_PAGE_TOKEN':'test','DEXY_FB_GRAPH_VERSION':'v27.0'}),patch.object(ap,'graph',side_effect=[{'data':[{'attachments':{'data':[{'target':{'id':'200'},'type':'reel'}]}}]},{'data':[{'id':'200','description':'My Movie episode 2'}]}]):
            j=self.pub.scan('My Movie',True)
            self.assertEqual([(x['id'],x['number']) for x in j['candidates'] if x['source']=='facebook'],[('200',2)])
    def test_assembly_requires_explicit_complete_count(self):
        j=self.pub.scan('My Movie',False)
        selection=[{'index':0,'number':1},{'index':1,'number':2}]
        for bad in ({}, {'expected_count':3}, {'expected_count':10**10}):
            with self.assertRaises(ValueError):self.pub.action('assemble',dict(id=j['id'],selection=selection,confirm=True,**bad))
    def test_youtube_resumable_request_is_private(self):
        from unittest.mock import Mock
        movie=self.root/'movie.mp4';movie.write_bytes(b'12345678')
        init=Mock(headers={'Location':'https://www.googleapis.com/upload/test'})
        partial=Mock(status_code=308,headers={'Range':'bytes=0-3'})
        finished=Mock(status_code=200);finished.json.return_value={'id':'test-video'}
        receipt=Mock();progress=Mock()
        with patch.object(ap,'CHUNK',4),patch.object(ap,'youtube_token',return_value={'Authorization':'Bearer test'}),patch.object(ap,'http',return_value=init) as request,patch.object(ap.requests,'put',side_effect=[partial,finished]) as put:
            ident=ap.upload_private(movie,{'title':'My Movie','description':'Test','tags':[]},False,True,progress,receipt)
            self.assertEqual(ident,'test-video')
            self.assertEqual(request.call_args.kwargs['json']['status']['privacyStatus'],'private')
            self.assertEqual(request.call_args.kwargs['params']['notifySubscribers'],'false')
            self.assertEqual([x.kwargs['headers']['Content-Range'] for x in put.call_args_list],['bytes 0-3/8','bytes 4-7/8'])
            receipt.assert_called_once_with('test-video')
    def test_hybrid_validation_and_render_keeps_original(self):
        paths=[self.clip(a['name']) for a in self.assets]
        j=self.pub.scan('My Movie',False); ident=j['id']
        self.pub.action('assemble',{'id':ident,'selection':[{'index':0,'number':1},{'index':1,'number':2}],'expected_count':2,'confirm':True})
        j=self.wait(ident);self.assertEqual(j['state'],'ready',j)
        folder=self.pub.folder(ident);source=folder/'movie.mp4';original=source.read_bytes()
        duration=ap.probe(source)[2]
        plan={'version':1,'job_id':ident,'source_duration':duration,'first_episode':5,
              'omission_notes':'First 0.25 sec already published; remove 0.75–1.0 duplicate.',
              'reels':[{'number':5,'segments':[{'start':.25,'end':.75},{'start':1.,'end':1.75}],
                        'cover_time':.5,'caption':'Episode 5','reason':'Natural ending'}]}
        checked=self.pub.action('hybrid-validate',{'id':ident,'plan':plan})
        self.assertAlmostEqual(checked['reels'][0]['duration'],1.25)
        for bad in [dict(plan,job_id='wrong'),dict(plan,omission_notes=''),dict(plan,source_duration=float('nan')),
                    dict(plan,reels=[dict(plan['reels'][0],segments=[{'start':.25,'end':1.25},{'start':1.,'end':1.75}])]),
                    dict(plan,reels=[dict(plan['reels'][0],number=7)])]:
            with self.assertRaises(ValueError):self.pub.action('hybrid-validate',{'id':ident,'plan':bad})
        with self.assertRaises(ValueError):self.pub.action('hybrid-render',{'id':ident,'plan':plan,'confirm':False})
        self.pub.action('hybrid-render',{'id':ident,'plan':plan,'confirm':True})
        j=self.wait(ident);self.assertEqual(j['state'],'ready',j);self.assertIn('hybrid',j)
        r=j['hybrid']['plan']['reels'][0];video=self.pub.hybrid_media(folder,j,r['video']);cover=self.pub.hybrid_media(folder,j,r['cover'])
        v,a,d=ap.probe(video); self.assertEqual((v['width'],v['height']),(1080,1920));self.assertIsNotNone(a);self.assertLess(d,180)
        self.assertTrue(cover.exists()); self.assertEqual(source.read_bytes(),original)
        with self.assertRaises(ValueError):self.pub.hybrid_media(folder,j,'../job.json')
        self.assertTrue(all(x.exists() for x in paths))

    def test_restart_blocks_retry_of_unknown_upload(self):
        j=self.pub.scan('My Movie',False);p=self.pub.folder(j['id']);j['state']='uploading';self.pub.save(p,j)
        self.assertEqual(self.pub.read(p)['state'],'upload_uncertain')
        with self.assertRaises(ValueError):self.pub.action('upload',{'id':j['id'],'confirm':True})

if __name__=='__main__':unittest.main()
