"""Private native studio UI. Only reachable through the authenticated Caddy proxy."""
import os, json, time, re, threading, secrets, shutil, mimetypes
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs, unquote, quote
import engine as e
ROOT=Path(os.environ.get('DEXY_DATA_DIR','/var/data/projects')).resolve()
ROOT.mkdir(parents=True,exist_ok=True)
UI=Path(__file__).with_name('studio.html')
LOCK=threading.RLock()
KEYS={'argo':os.environ.get('ARGOLINK_API_KEY',''),'ai':os.environ.get('OPENAI_API_KEY','')}
PENDING={}
MAX_UPLOAD=100*1024*1024

def project(name):
    if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9 _-]{1,70}',name) or not name.strip():raise ValueError('Invalid project name.')
    p=ROOT/name
    if p.is_symlink():raise ValueError('Invalid project.')
    p.mkdir(exist_ok=True)
    for sub in ('Media','Voices'):
        d=p/sub
        if d.is_symlink():raise ValueError('Invalid storage directory.')
        d.mkdir(exist_ok=True)
    return p

def files(p):
    result=[]
    for sub in ('Media','Voices'):
        for f in (p/sub).iterdir():
            if f.is_symlink() or not f.is_file() or f.suffix.lower() not in e.VIDEO|e.IMAGE|{'.wav'}:continue
            result.append({'name':f.name,'kind':e.media_category(f),'size':f.stat().st_size,'date':f.stat().st_mtime,'url':'/studio-api/media?project='+quote(p.name)+'&file='+quote(f.name)})
    return sorted(result,key=lambda x:x['date'],reverse=True)

def spaces_info(names):
    out=[]
    for name in names:
        p=project(name);media=files(p);covers=[x for x in media if Path(x['name']).suffix.lower() in e.IMAGE|e.VIDEO]
        updated=max([p.stat().st_mtime]+[x['date'] for x in media])
        out.append({'name':name,'cover':covers[0]['name'] if covers else None,'updated':updated})
    return sorted(out,key=lambda x:x['updated'],reverse=True)

def target(p,name):
    if not isinstance(name,str) or Path(name).name!=name or Path(name).suffix.lower() not in e.VIDEO|e.IMAGE|{'.wav'}:raise ValueError('Invalid file.')
    q=p/('Voices' if name.lower().endswith('.wav') else 'Media')/name
    if not q.is_file() or q.is_symlink():raise ValueError('File not found.')
    return q

def records(p):
    r={}
    for name in ('jobs.jsonl','extensions.jsonl','extension_jobs.jsonl'):
        j=p/name
        if not j.exists():continue
        for line in j.read_text(encoding='utf-8').splitlines():
            try:
                x=json.loads(line); tid=x['task_id'];e.job_path(tid);r.setdefault(tid,{}).update(x)
            except (ValueError,TypeError,KeyError):continue
    return r

def append(p,item):
    e.save_chat(p,e.read_chat(p)+[item])

def error_text(ex):
    msg=str(ex)
    for k in KEYS.values():
        if k:msg=msg.replace(k,'[redacted]')
    return re.sub(r'https?://\S+','[URL redacted]',msg)[:900]

class Handler(BaseHTTPRequestHandler):
    server_version='DexyStudio/4.0';protocol_version='HTTP/1.0'
    def log_message(self,fmt,*args):pass
    def reply(self,obj,status=200):
        data=json.dumps(obj,ensure_ascii=False).encode();self.send_response(status);self.send_header('Content-Type','application/json; charset=utf-8');self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','private, no-store');self.end_headers();self.wfile.write(data)
    def jsonbody(self):
        n=int(self.headers.get('Content-Length','0'))
        if n<1 or n>256*1024 or self.headers.get('Content-Type','').split(';')[0]!='application/json':raise ValueError('Invalid request body.')
        x=json.loads(self.rfile.read(n));
        if not isinstance(x,dict):raise ValueError('Invalid request.')
        return x
    def guard(self):
        # Cross-site forms and fetches cannot supply this header without a successful CORS preflight.
        if self.headers.get('X-Dexy-Request')!='1':raise PermissionError('Missing request protection.')
        origin=self.headers.get('Origin')
        if origin and urlsplit(origin).netloc.lower()!=self.headers.get('Host','').lower():raise PermissionError('Cross-origin request rejected.')
    def do_GET(self):
        u=urlsplit(self.path);q={k:v[0] for k,v in parse_qs(u.query).items()}
        try:
            if u.path=='/_stcore/health':return self.reply({'ok':True,'version':'4.0'} if UI.is_file() else {'error':'Studio UI missing'},200 if UI.is_file() else 503)
            if u.path=='/':
                b=UI.read_bytes();self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(b)));self.send_header('Cache-Control','private, no-store');self.end_headers();self.wfile.write(b);return
            if u.path=='/studio-api/state':
                projects=sorted(p.name for p in ROOT.iterdir() if p.is_dir() and not p.is_symlink()) or ['My Movie']
                p=project(q.get('project',projects[0]));projects=sorted(set(projects+[p.name]));return self.reply({'project':p.name,'projects':projects,'spaces':spaces_info(projects),'history':[dict(x,approval=None) if x.get('approval') not in PENDING else x for x in e.read_chat(p)],'files':files(p),'jobs':records(p),'connected':{k:bool(v) for k,v in KEYS.items()},'models':e.MODELS,'extensionRates':e.EXT_RATES})
            if u.path=='/studio-api/media':return self.media(target(project(q['project']),q['file']),q.get('download')=='1')
            if u.path=='/studio-api/status':
                p=project(q['project']);tid=q['task'];record=records(p).get(tid)
                if not record:raise ValueError('Task not found in this project.')
                d=e.status(KEYS['argo'],tid);st=str(d.get('status','unknown')).lower()
                return self.reply({'status':st,'progress':d.get('progress'),'eta':d.get('estimated_seconds_remaining'),'submitted_at':record.get('submitted_at'),'saved':record.get('saved') or record.get('extension')})
            return self.reply({'error':'Not found'},404)
        except (BrokenPipeError,ConnectionResetError):return
        except Exception as ex:self.reply({'error':error_text(ex)},400)
    def media(self,p,download):
        n=p.stat().st_size;start=0;end=n-1;status=200
        r=self.headers.get('Range','')
        if r:
            m=re.fullmatch(r'bytes=(\d*)-(\d*)',r)
            if not m or not n or not (m[1] or m[2]):self.send_response(416);self.send_header('Content-Range',f'bytes */{n}');self.end_headers();return
            if not m[1]:start=max(0,n-int(m[2]))
            else:start=int(m[1]);end=min(n-1,int(m[2])) if m[2] else n-1
            if start>end or start>=n:self.send_response(416);self.send_header('Content-Range',f'bytes */{n}');self.end_headers();return
            status=206
        self.send_response(status);self.send_header('Content-Type',mimetypes.guess_type(p.name)[0] or 'application/octet-stream');self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(max(0,end-start+1)));self.send_header('Cache-Control','private, no-store');self.send_header('X-Content-Type-Options','nosniff')
        if status==206:self.send_header('Content-Range',f'bytes {start}-{end}/{n}')
        if download:self.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(p.name))
        self.end_headers()
        with p.open('rb') as f:
            f.seek(start);remaining=end-start+1
            while remaining>0:
                b=f.read(min(remaining,256*1024))
                if not b:break
                self.wfile.write(b);remaining-=len(b)
    def do_POST(self):
        try:
            self.guard();u=urlsplit(self.path);q={k:v[0] for k,v in parse_qs(u.query).items()}
            if u.path=='/studio-api/upload':
                p=project(q['project']);name=q['name'];ext=Path(name).suffix.lower();size=int(self.headers.get('Content-Length','0'))
                if ext not in e.VIDEO|e.IMAGE|{'.wav'} or not 0<size<=MAX_UPLOAD:raise ValueError('Use a video, image or WAV file up to 100 MiB.')
                dest=e.unique(p/('Voices' if ext=='.wav' else 'Media'),Path(name).stem,ext);tmp=dest.with_suffix(dest.suffix+'.part')
                try:
                    with tmp.open('wb') as f:
                        remaining=size
                        while remaining:
                            b=self.rfile.read(min(remaining,256*1024))
                            if not b:raise ValueError('Incomplete upload.')
                            f.write(b);remaining-=len(b)
                    tmp.replace(dest)
                finally:tmp.unlink(missing_ok=True)
                return self.reply({'name':dest.name})
            b=self.jsonbody()
            if u.path=='/studio-api/keys':
                for k in KEYS:
                    if isinstance(b.get(k),str) and b[k].strip():KEYS[k]=b[k].strip()[:4096]
                return self.reply({'connected':{k:bool(v) for k,v in KEYS.items()}})
            p=project(b.get('project','My Movie'))
            with LOCK:
                if u.path=='/studio-api/project':return self.reply({'project':p.name})
                if u.path=='/studio-api/delete':
                    if b.get('confirm') is not True:raise ValueError('Confirm deletion first.')
                    t=target(p,b['file']);e.delete_media(t.parent,[t]);return self.reply({'ok':True})
                if u.path=='/studio-api/combine':
                    if b.get('approve') is not True:raise ValueError('Approval required.')
                    original,extension=target(p,b['source']),target(p,b['extension'])
                    if original==extension or any(x.suffix.lower() not in e.VIDEO for x in (original,extension)):raise ValueError('Select two distinct video files.')
                    out=e.unique(p/'Media','joined_original_quality_'+original.stem,'.mp4')
                    try:e.combine_extension(original,extension,out,allow_reencode=False)
                    except Exception:out.unlink(missing_ok=True);raise
                    append(p,{'role':'assistant','text':'Full original and continuation joined without recompression. Both originals are preserved.','outputs':[out.name]})
                    return self.reply({'name':out.name})
                if u.path=='/studio-api/chat':
                    command=str(b.get('text','')).strip();mode=b.get('mode','local');names=b.get('files',[])
                    if not command or len(command)>12000 or not isinstance(names,list) or len(names)>9:raise ValueError('Enter a message and up to nine attachments.')
                    chosen=[target(p,n) for n in names];h=e.read_chat(p);new={'role':'user','text':command,'attachments':names};plan={'action':'none'}
                    if mode=='local':plan=e.local_chat(command,[x for x in chosen if x.suffix.lower()!='.wav'])
                    elif mode=='ai':
                        if not KEYS['ai']:raise ValueError('Connect OpenAI in Settings first.')
                        plan,_=e.analyze(KEYS['ai'],str(b.get('model','gpt-5.4-mini'))[:100],command,[x for x in chosen if x.suffix.lower()!='.wav'][:3],4,history=h)
                    else:raise ValueError('Select a supported chat mode.')
                    item={'role':'assistant','text':str(plan.get('message','Ready.'))[:12000]}
                    if plan.get('action') in e.CHAT_ACTIONS and chosen:
                        token=secrets.token_urlsafe(24);PENDING[token]=(p.name,plan,[x.name for x in chosen if x.suffix.lower()!='.wav'],time.time());item['approval']=token
                        for t,v in list(PENDING.items()):
                            if time.time()-v[3]>3600:PENDING.pop(t,None)
                    e.save_chat(p,h+[new,item]);return self.reply({'ok':True})
                if u.path=='/studio-api/action':
                    t=b.get('token');item=PENDING.get(t)
                    if not item or item[0]!=p.name or time.time()-item[3]>3600:raise ValueError('Action expired. Send the command again.')
                    if b.get('approve') is not True:raise ValueError('Approval required.')
                    PENDING.pop(t);out=e.chat_execute(item[1],item[2],p/'Media',p/'Voices');append(p,{'role':'assistant','text':'Saved to your library.','outputs':[x.name for x in out]});return self.reply({'ok':True,'references':[x.name for x in out] if item[1]['action']=='set_reference' else []})
                if u.path=='/studio-api/generate':
                    if b.get('approve') is not True:raise ValueError('Approve the paid request first.')
                    req=str(b.get('request',''))
                    if not re.fullmatch(r'[A-Za-z0-9-]{12,100}',req):raise ValueError('Invalid request identifier.')
                    journal=p/'studio_requests.jsonl'
                    if journal.exists() and any(x.get('request')==req for x in map(json.loads,journal.read_text().splitlines())):raise ValueError('This request has already been attempted. Check ArgoLink before retrying.')
                    prompt=str(b.get('text','')).strip();model=b.get('model');sec=int(b.get('seconds'));res=b.get('resolution');ratio=b.get('ratio');chosen=[target(p,x) for x in b.get('files',[])];imgs=[x for x in chosen if x.suffix.lower() in e.IMAGE];voices=[x for x in chosen if x.suffix.lower()=='.wav'];vids=[x for x in chosen if x.suffix.lower() in e.VIDEO];ext=b.get('mode')=='extend'
                    if not KEYS['argo'] or not prompt or len(prompt)>12000 or len(chosen)>9:raise ValueError('Connect ArgoLink and enter a prompt (maximum nine references).')
                    if ext:
                        if len(vids)!=1:raise ValueError('Attach exactly one source video to extend.')
                        context=min(float(b.get('context',10)),e.info(vids[0])['duration']);_,estimate=e.extension_estimate(context,sec,res)
                    else:
                        if vids:raise ValueError('Choose Extend to use video footage as a reference.')
                        if model not in e.MODELS or res not in e.MODELS[model] or ratio not in {'16:9','9:16','1:1'} or not 4<=sec<=(30 if model=='seedance-2.5' else 15):raise ValueError('Invalid generation settings.')
                        rate=e.MODELS[model][res];estimate=rate*sec if rate is not None else None
                    with journal.open('a') as f:f.write(json.dumps({'request':req,'at':time.time()})+'\n')
                    if ext:tid=e.submit_extension(KEYS['argo'],vids[0],prompt,sec,res,'forward',context,imgs,voices,True)
                    else:tid=e.submit(KEYS['argo'],model,prompt,sec,res,ratio,imgs,'reference',voices)
                    e.job_path(tid);row={'task_id':tid,'submitted_at':time.time(),'model':'seedance-2.5' if ext else model,'seconds':sec,'resolution':res,'estimated_usd':estimate,'time':time.strftime('%Y-%m-%d %H:%M:%S'),'kind':'extension' if ext else 'generation'}
                    if ext:row.update({'source':vids[0].name,'direction':'forward','context_seconds':context,'new_seconds':sec})
                    with (p/('extensions.jsonl' if ext else 'jobs.jsonl')).open('a') as f:f.write(json.dumps(row)+'\n')
                    e.save_chat(p,e.read_chat(p)+[{'role':'user','text':prompt,'attachments':[x.name for x in chosen]},{'role':'assistant','text':'Your '+('continuation' if ext else 'video')+' is rendering.',**row}]);return self.reply({'task':tid})
                if u.path=='/studio-api/save':
                    tid=b['task'];r=records(p).get(tid)
                    if not r:raise ValueError('Unknown task.')
                    prefix='extension_' if r.get('kind')=='extension' or r.get('source') else 'generated_'
                    old=next((x for x in (p/'Media').glob(prefix+tid+'*.mp4') if x.is_file() and not x.is_symlink()),None)
                    if old:return self.reply({'name':old.name})
                    if str(e.status(KEYS['argo'],tid).get('status')).lower()!='done':raise ValueError('Generation is not ready.')
                    dest=e.download(KEYS['argo'],tid,e.unique(p/'Media',prefix+tid,'.mp4'))
                    with (p/('extensions.jsonl' if prefix=='extension_' else 'jobs.jsonl')).open('a') as f:f.write(json.dumps({'task_id':tid,'saved':dest.name,**({'extension':dest.name} if prefix=='extension_' else {})})+'\n')
                    return self.reply({'name':dest.name})
                return self.reply({'error':'Not found'},404)
        except PermissionError as ex:self.reply({'error':error_text(ex)},403)
        except (BrokenPipeError,ConnectionResetError):return
        except Exception as ex:self.reply({'error':error_text(ex)},400)

if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8502),Handler).serve_forever()
