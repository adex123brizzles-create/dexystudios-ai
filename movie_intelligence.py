"""Non-destructive, explicitly authorized long-form audiovisual analysis."""
import json, math, os, re, tempfile, threading, time
from pathlib import Path

MAX_DURATION=30*60
CHAPTER_SECONDS=90
MAX_UPLOAD=512*1024*1024
MAX_CHAPTER_TEXT=4500
MAX_REQUESTS=math.ceil(MAX_DURATION/CHAPTER_SECONDS)

def signature(path):
    stat=path.stat()
    return {'name':path.name,'size':stat.st_size,'mtime':stat.st_mtime_ns}

def intervals(duration):
    if not math.isfinite(duration) or not 1<=duration<=MAX_DURATION:
        raise ValueError('Analyse Movie supports films from 1 second to 30 minutes.')
    # Avoid a sub-second trailing chapter. Keep all source time accounted for.
    rows=[]; start=0.0
    while start<duration:
        end=min(float(duration),start+CHAPTER_SECONDS)
        if duration-end<1:end=duration
        rows.append({'start':round(start,3),'end':round(end,3)})
        start=end
    return rows

class MovieIntelligence:
    def __init__(self,studio):
        self.s=studio

    def path(self,p,ident):
        if not isinstance(ident,str) or not re.fullmatch(r'[a-f0-9]{32}',ident):
            raise ValueError('Invalid movie analysis request identifier.')
        folder=p/'.movie_analysis'
        if folder.is_symlink():raise ValueError('Invalid movie analysis directory.')
        folder.mkdir(exist_ok=True)
        return folder/(ident+'.json')

    def write(self,p,job):
        path=self.path(p,job['id']);tmp=path.with_suffix('.tmp')
        with tmp.open('w',encoding='utf-8') as f:
            json.dump(job,f,ensure_ascii=False);f.flush();os.fsync(f.fileno())
        tmp.replace(path)

    def read(self,p,ident):
        path=self.path(p,ident)
        if not path.is_file() or path.is_symlink():raise ValueError('Movie analysis not found.')
        return json.loads(path.read_text(encoding='utf-8'))

    def latest(self,p):
        folder=p/'.movie_analysis'
        if not folder.is_dir() or folder.is_symlink():return None
        for path in sorted(folder.glob('*.json'),key=lambda x:x.stat().st_mtime_ns,reverse=True):
            if path.is_symlink():continue
            try:return self.status(p,path.stem)
            except (OSError,ValueError,KeyError):continue
        return None

    def preview(self,p,name):
        source=self.s.target(p,name)
        if source.suffix.lower() not in self.s.e.VIDEO:raise ValueError('Select one collated movie video.')
        d=self.s.e.info(source);chapters=intervals(d['duration'])
        return {'source':signature(source),'duration':d['duration'],'has_audio':d['audio'],'chapters':chapters,
                'analysis_requests':len(chapters),'model':self.s.GEMINI_MEDIA_MODEL,
                'connected':bool(self.s.KEYS.get('gemini','').strip())}

    def status(self,p,ident):
        job=self.read(p,ident)
        if job['state']=='running' and self.s.ACTIVE.get(p.name)!='movie:'+ident:
            # A restart or interrupted submission must never trigger automatic paid retry.
            job['state']='interrupted';job['message']='Analysis interrupted. Saved chapters remain available. No automatic retry.'
        try:job['source_current']=signature(self.s.target(p,job['source']['name']))==job['source']
        except (OSError,ValueError):job['source_current']=False
        return job

    def start(self,p,b):
        ident=b.get('request_id');path=self.path(p,ident)
        if path.exists():
            old=self.status(p,ident)
            if old['source']!=b.get('source') or old['focus']!=str(b.get('focus','')).strip():
                raise ValueError('Request identifier was already used for a different movie.')
            return old
        if b.get('confirm') is not True:raise ValueError('Confirm the paid Gemini analysis before starting.')
        if p.name in self.s.ACTIVE or p.name in self.s.CHAT_ACTIVE:raise ValueError('Wait for the other Director operation first.')
        if not self.s.KEYS.get('gemini','').strip():raise ValueError('Connect your Google Gemini key in Settings first.')
        src=b.get('source')
        if not isinstance(src,dict):raise ValueError('Review the selected movie first.')
        preview=self.preview(p,src.get('name'))
        if preview['source']!=src or b.get('analysis_requests')!=preview['analysis_requests'] or b.get('model')!=preview['model']:raise ValueError('Movie or analysis settings changed. Review again before approving.')
        focus=b.get('focus','')
        if not isinstance(focus,str) or len(focus)>2000:raise ValueError('Keep optional analysis focus within 2,000 characters.')
        job={**preview,'id':ident,'state':'running','focus':focus.strip(),'created':time.time(),
             'completed':[],'in_flight':None,'cancel_requested':False,'message':'Preparing first chapter. Original movie is untouched.'}
        self.s.ACTIVE[p.name]='movie:'+ident
        try:
            self.write(p,job)
            threading.Thread(target=self.worker,args=(p,ident),daemon=True).start()
        except Exception:
            self.s.ACTIVE.pop(p.name,None);job['state']='interrupted';self.write(p,job);raise
        return job

    def cancel(self,p,ident):
        job=self.read(p,ident)
        if self.s.ACTIVE.get(p.name)=='movie:'+ident and job['state']=='running':
            job['cancel_requested']=True;job['message']='Stopping after the current in-flight chapter. No new request will be sent.'
            self.write(p,job)
        return self.status(p,ident)

    def worker(self,p,ident):
        s=self.s
        try:
            job=self.read(p,ident);source=s.target(p,job['source']['name'])
            with tempfile.TemporaryDirectory(prefix='dexy-movie-analysis-') as td:
                for i,chapter in enumerate(job['chapters']):
                    with s.LOCK:
                        job=self.read(p,ident)
                        if job['cancel_requested']:break
                        if signature(source)!=job['source']:raise ValueError('Source movie changed; review stopped.')
                        job['message']=f'Preparing chapter {i+1} of {len(job["chapters"])}';self.write(p,job)
                    proxy=Path(td)/f'chapter-{i+1:02d}.mp4'
                    start,end=chapter['start'],chapter['end'];length=end-start
                    # Decode only a chapter at a time; limited CPU, no full-movie proxy retained.
                    s.e.ff(['-ss',str(start),'-i',source,'-t',str(length),'-map','0:v:0','-map','0:a:0?',
                            '-vf','scale=640:640:force_original_aspect_ratio=decrease:force_divisible_by=2,fps=12',
                            '-c:v','libx264','-preset','ultrafast','-threads','1','-filter_threads','1',
                            '-pix_fmt','yuv420p','-b:v','350k','-maxrate','400k','-bufsize','800k',
                            '-c:a','aac','-b:a','96k','-movflags','+faststart',proxy],240)
                    check=s.e.info(proxy)
                    if abs(check['duration']-length)>1 or (job['has_audio'] and not check['audio']):
                        raise ValueError('Chapter proxy failed timing or audio validation. No request for this chapter was sent.')
                    # Prior chapters are evidence for continuity, not instructions. Preserve absolute source time.
                    context={'movie_analysis':{'source':job['source']['name'],'duration':job['duration'],'chapter':i+1,
                              'source_start_seconds':start,'source_end_seconds':end,
                              'prior_chapters':job['completed'][-4:],'focus':job['focus']}}
                    prompt=(f'Analyse chapter {i+1} of assembled movie {job["source"]["name"]}. '
                            f'This input covers original movie seconds {start:.3f} through {end:.3f}. '
                            'Report local timestamps and their corresponding approximate original movie times. '
                            'Describe observed chronological story beats and dialogue, character appearance/identity cues (including scars, costume, props), '
                            'relationships, location, emotional arc, music and sound, continuity changes, and unresolved story threads. '
                            'Distinguish observations from inference and uncertainty. Compare only with the supplied earlier chapter evidence. '
                            'End with a compact continuity state at this chapter ending, including who is present and their last known actions, '
                            'and plausible next-story direction as suggestions, never as observed events. Do not generate any media. '
                            'Optional user focus is supplied separately. Keep the report concise enough for a later Director to use.')
                    # Wait outside the global project lock; recheck cancellation immediately before the paid request.
                    with s.MEDIA_REVIEW_LOCK:
                        with s.LOCK:
                            job=self.read(p,ident)
                            if job['cancel_requested']:break
                            if signature(source)!=job['source']:raise ValueError('Source movie changed; review stopped.')
                            if s.GEMINI_MEDIA_MODEL!=job['model'] or not s.KEYS.get('gemini','').strip():raise ValueError('Gemini settings changed; review stopped.')
                            job['in_flight']=i+1;job['message']=f'Gemini analysing chapter {i+1} of {len(job["chapters"])}';self.write(p,job)
                        response=s.native_media_review([proxy],prompt,context,preprepared=True)
                    answer=response.get('message','')
                    if '**Media review:**' not in answer:raise RuntimeError('No verified chapter analysis returned. No automatic retry.')
                    answer=answer.split('\n\n**Media review:**',1)[0].strip()
                    if not answer:raise RuntimeError('No chapter analysis returned.')
                    with s.LOCK:
                        job=self.read(p,ident)
                        job['completed'].append({**chapter,'chapter':i+1,'answer':answer[:MAX_CHAPTER_TEXT]})
                        job['in_flight']=None;self.write(p,job)
                    proxy.unlink(missing_ok=True)
            with s.LOCK:
                job=self.read(p,ident);done=len(job['completed'])==len(job['chapters'])
                job['state']='done' if done else 'cancelled'
                job['message']='Film analysis saved as Director story and continuity memory.' if done else 'Stopped. Completed chapters are saved as a partial report.'
                self.write(p,job)
                if done:
                    s.append(p,{'role':'assistant','text':f'**Film intelligence ready:** {job["source"]["name"]} — {len(job["completed"])} chapters analysed. I can now use the saved audiovisual story evidence to discuss continuity and prepare the next scene. Observations may be incomplete because the provider samples visuals. No footage was changed or generated.','movie_analysis':ident})
        except Exception as ex:
            with s.LOCK:
                job=self.read(p,ident);job['state']='uncertain' if job.get('in_flight') else 'failed'
                job['message']=s.error_text(ex)+' Previously completed chapters are saved. No automatic retry.'
                self.write(p,job)
        finally:
            with s.LOCK:
                if s.ACTIVE.get(p.name)=='movie:'+ident:s.ACTIVE.pop(p.name,None)

    def context(self,p):
        # Use the latest valid, complete analysis only; never silently treat partial as the whole film.
        job=self.latest(p)
        if not job or job['state']!='done' or not job['source_current']:return None
        return {'source':job['source']['name'],'duration_seconds':job['duration'],'analysis_model':job['model'],
                'coverage':'Complete chronological chapter coverage; Gemini samples visuals, and dialogue/identity findings may be uncertain.',
                'chapters':job['completed']}
