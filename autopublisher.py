"""Owner-only, independent movie assembly and publishing workflow."""
import json
import math
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import requests
from PIL import Image, ImageDraw, ImageFont

VIDEO_EXT = {'.mp4', '.mov', '.mkv', '.webm', '.avi', '.m4v'}
CHUNK = 8 * 1024 * 1024
RESERVE = 256 * 1024 * 1024
GRAPH = 'https://graph.facebook.com/'
YT = 'https://www.googleapis.com/youtube/v3/'
EPISODE = re.compile(r'\b(?:episode|ep|part)[\s._#-]*(\d{1,3})\b', re.I)


def normalized(text):
    return ' '.join(re.findall(r'[^\W_]+', str(text).casefold()))


def episode(text):
    m = EPISODE.search(str(text).replace('_', ' '))
    return int(m[1]) if m and int(m[1]) else None


def env(*names):
    values = [os.getenv(n, '').strip() for n in names]
    if not all(values):
        raise ValueError('Configure ' + ', '.join(n for n, v in zip(names, values) if not v) + ' on the server.')
    return values


def http(method, url, **kw):
    try:
        r = requests.request(method, url, timeout=(15, 90), allow_redirects=False, **kw)
        if not 200 <= r.status_code < 300:
            raise ValueError(f'Provider returned HTTP {r.status_code}. Check permissions and account configuration.')
        return r
    except requests.RequestException:
        raise ValueError('Provider connection failed. Check connectivity and retry.') from None


def graph(path, params):
    token, version, page = env('DEXY_FB_PAGE_TOKEN', 'DEXY_FB_GRAPH_VERSION', 'DEXY_FB_PAGE_ID')
    if not re.fullmatch(r'v\d+\.\d+', version) or not page.isdigit():
        raise ValueError('Invalid Facebook Page configuration.')
    return http('GET', GRAPH + version + '/' + path, params=params,
                headers={'Authorization': 'Bearer ' + token}).json()


def facebook_catalog():
    """Only enumerate the configured owner's Page, never arbitrary video URLs."""
    page, = env('DEXY_FB_PAGE_ID')
    results, warnings = {}, []
    # Published posts and Reels are separate surfaces in current Graph versions.
    for edge, fields in [
        ('published_posts', 'message,created_time,attachments{target,type,subattachments{target,type}}'),
        ('video_reels', 'id,description,title,created_time'),
    ]:
        cursor = None
        try:
            for _ in range(100):
                params = {'fields': fields, 'limit': 100}
                if cursor:
                    params['after'] = cursor
                data = graph(page + '/' + edge, params)
                for row in data.get('data', []):
                    if edge == 'video_reels':
                        candidates = [row.get('id')]
                    else:
                        attachments = row.get('attachments', {}).get('data', [])
                        attachments += [a for item in attachments for a in item.get('subattachments', {}).get('data', [])]
                        candidates = [a.get('target', {}).get('id') for a in attachments
                                      if any(kind in str(a.get('type', '')).lower() for kind in ('video', 'reel'))]
                    for ident in candidates:
                        if not str(ident).isdigit():
                            continue
                        label = ' '.join(str(row.get(k) or '') for k in ('title', 'description', 'message')).strip()
                        # A post may have no caption while its Reel contains the episode title.
                        # Retain both distinct labels instead of silently dropping the Reel.
                        key = str(ident)
                        existing = results.get(key, {}).get('label', '')
                        if not existing:
                            results[key] = {'id': key, 'label': label[:4000]}
                        elif label and label != existing and label not in existing:
                            results[key]['label'] = (existing + ' | ' + label)[:4000]
                paging = data.get('paging', {})
                if not paging.get('next'):
                    break
                after = paging.get('cursors', {}).get('after')
                if not after or after == cursor:
                    warnings.append(edge + ': pagination incomplete.'); break
                cursor = after
            else:
                warnings.append(edge + ': catalog limit reached.')
        except (ValueError, KeyError, TypeError):
            warnings.append(edge + ': unavailable; check Page permissions.')
    return list(results.values()), warnings


def disk_check(folder, need=0):
    if shutil.disk_usage(folder).free < RESERVE + need:
        raise ValueError('Not enough disk space for this movie. Free space or expand the Render disk.')


def download_video(ident, dest):
    page, = env('DEXY_FB_PAGE_ID')
    row = graph(ident, {'fields': 'id,from,source'})
    if str(row.get('id')) != ident or str(row.get('from', {}).get('id')) != page:
        raise ValueError('Facebook did not confirm that this video belongs to your configured Page.')
    url = row.get('source') or ''
    host = urlsplit(url).hostname or ''
    if urlsplit(url).scheme != 'https' or not (host.endswith('.fbcdn.net') or host.endswith('.fbsbx.com')):
        raise ValueError('Facebook did not provide an accessible video file. Select an original Library file instead.')
    with http('GET', url, stream=True) as response:
        for_check = int(response.headers.get('Content-Length', '0') or 0)
        disk_check(dest.parent, for_check)
        with dest.open('wb') as f:
            for chunk in response.iter_content(1024 * 1024):
                disk_check(dest.parent, len(chunk))
                f.write(chunk)


def run(args, timeout=3600):
    try:
        proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=True)
        return proc.stdout
    except (subprocess.SubprocessError, OSError):
        raise ValueError('Media processing failed. Check that the selected episodes are valid videos and disk space is available.') from None


def probe(path):
    d = json.loads(run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-show_data_hash', 'sha256', '-of', 'json', str(path)], 60))
    streams = d.get('streams', [])
    v = next((s for s in streams if s['codec_type'] == 'video' and not s.get('disposition', {}).get('attached_pic')), None)
    a = next((s for s in streams if s['codec_type'] == 'audio'), None)
    duration = float(d.get('format', {}).get('duration', 0))
    if not v or not 0 < duration <= 24*3600:
        raise ValueError('An episode has no valid video or duration.')
    return v, a, duration


def signature(info):
    v, a, _ = info
    if v['codec_name'] != 'h264' or (a and a['codec_name'] != 'aac'):
        return None
    if any(x.get('side_data_type') == 'Display Matrix' for x in v.get('side_data_list', [])):
        return None
    keys = ('codec_name', 'profile', 'width', 'height', 'pix_fmt', 'sample_aspect_ratio', 'r_frame_rate', 'time_base', 'extradata_hash')
    ak = ('codec_name', 'sample_rate', 'channels', 'channel_layout', 'time_base', 'extradata_hash')
    return tuple(v.get(k) for k in keys), tuple(a.get(k) for k in ak) if a else None


def assemble(paths, folder, progress):
    infos = [probe(p) for p in paths]
    total = sum(i[2] for i in infos)
    disk_check(folder, sum(p.stat().st_size for p in paths))
    signatures = [signature(i) for i in infos]
    copy = signatures[0] is not None and all(s == signatures[0] for s in signatures)
    # Safe numeric filenames for the concat demuxer. All source media stays untouched.
    output = folder / 'movie.mp4'
    def concat(items):
        listing = folder / 'concat.txt'
        listing.write_text(''.join(f"file '{p.name}'\n" for p in items))
        run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'concat', '-safe', '1',
             '-i', str(listing), '-map', '0:v:0', '-map', '0:a:0?', '-c', 'copy',
             '-movflags', '+faststart', str(output)])
        if abs(probe(output)[2] - total) > max(1.0, len(paths)*0.15):
            raise ValueError('Assembly duration does not match the episode durations.')
    if copy:
        try:
            concat(paths)
            return 'stream copy (no re-encoding)', [i[2] for i in infos]
        except ValueError:
            output.unlink(missing_ok=True)
    # Normalize incompatible episodes to the first aspect ratio, without cropping.
    v = infos[0][0]
    scale = min(1, 1920/max(v['width'], v['height']))
    w, h = max(2, int(v['width']*scale)//2*2), max(2, int(v['height']*scale)//2*2)
    normalized_paths = []
    for idx, (p, (_, a, length)) in enumerate(zip(paths, infos)):
        progress(f'Normalizing episode {idx+1} of {len(paths)}')
        disk_check(folder, p.stat().st_size)
        dest = folder / f'normalized-{idx:03}.mp4'
        cmd = ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-threads', '1', '-i', str(p)]
        if not a:
            cmd += ['-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo']
        cmd += ['-map', '0:v:0', '-map', '0:a:0' if a else '1:a:0',
                '-vf', f'scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30',
                '-af', 'apad', '-t', f'{length:.6f}', '-c:v', 'libx264', '-threads', '1',
                '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p', '-c:a', 'aac',
                '-ar', '48000', '-ac', '2', '-b:a', '192k', str(dest)]
        run(cmd)
        normalized_paths.append(dest)
    disk_check(folder, sum(p.stat().st_size for p in normalized_paths))
    concat(normalized_paths)
    for p in normalized_paths:
        p.unlink()
    return 'high-quality CRF 18 normalization (mixed formats)', [i[2] for i in infos]


def validate_hybrid_plan(plan, job, source_duration):
    """Strictly interpret an external creative plan as timecodes, never code or paths."""
    if not isinstance(plan, dict) or plan.get('version') != 1 or plan.get('job_id') != job['id']:
        raise ValueError('Use a version 1 edit plan for this exact publishing job.')
    def seconds(value):
        if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or value > source_duration + .001:
            raise ValueError('Edit timecodes must be finite seconds within the source movie.')
        return round(min(value, source_duration), 3)
    def words(value, limit, required=True):
        if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
            raise ValueError('Include a short caption and editing rationale for every reel.')
        return value.strip()
    reported=plan.get('source_duration')
    if type(reported) not in (int,float) or not math.isfinite(reported) or abs(reported-source_duration)>.25:
        raise ValueError('The edit plan source duration no longer matches the movie.')
    first = plan.get('first_episode'); reels = plan.get('reels')
    if type(first) is not int or not 1 <= first <= 999 or not isinstance(reels, list) or not 1 <= len(reels) <= 150 or first+len(reels)-1 > 999:
        raise ValueError('Choose 1–150 consecutively numbered reels.')
    prev = 0.; result = []; gaps = []
    for i, reel in enumerate(reels):
        if not isinstance(reel, dict) or type(reel.get('number')) is not int or reel['number'] != first+i:
            raise ValueError('Reel episode numbers must be consecutive.')
        intervals = reel.get('segments')
        if not isinstance(intervals, list) or not 1 <= len(intervals) <= 12:
            raise ValueError('Each reel needs 1–12 chronological segments.')
        segments = []; length = 0.
        for segment in intervals:
            if not isinstance(segment, dict):raise ValueError('Invalid edit segment.')
            a,b = seconds(segment.get('start')), seconds(segment.get('end'))
            if b-a < .25 or a < prev:
                raise ValueError('Segments must be chronological, non-overlapping, and at least 0.25 seconds long.')
            if a-prev > .05:gaps.append({'start':prev,'end':a})
            length += b-a; prev=b; segments.append({'start':a,'end':b})
        if not 1 <= length <= 179:
            raise ValueError('Every reel must be 1–179 seconds long, leaving encoding headroom below three minutes.')
        cover=seconds(reel.get('cover_time'))
        if not any(seg['start'] <= cover < seg['end'] for seg in segments):
            raise ValueError('Choose a cover frame inside its reel.')
        result.append({'number':first+i,'segments':segments,'duration':round(length,3),'cover_time':cover,
                       'caption':words(reel.get('caption'),2200),'reason':words(reel.get('reason'),1000)})
    if source_duration-prev > .05:gaps.append({'start':prev,'end':source_duration})
    notes=words(plan.get('omission_notes',''),4000,required=bool(gaps))
    return {'version':1,'job_id':job['id'],'source_duration':source_duration,'first_episode':first,
            'reels':result,'omission_notes':notes,'omitted_ranges':gaps}


def hybrid_cover(movie, dest, title, number, at):
    run(['ffmpeg','-nostdin','-v','error','-y','-ss',str(at),'-i',str(movie),'-frames:v','1',
         '-vf','scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2', '-q:v','2',str(dest)],60)
    with Image.open(dest) as source:im=source.convert('RGB')
    draw=ImageDraw.Draw(im)
    font=ImageFont.truetype('DejaVuSans-Bold.ttf', 54)
    big=ImageFont.truetype('DejaVuSans-Bold.ttf', 220)
    label=ImageFont.truetype('DejaVuSans-Bold.ttf', 46)
    for size in range(54,19,-2):
        font=ImageFont.truetype('DejaVuSans-Bold.ttf',size)
        if draw.textlength(title.upper(),font=font)<=992:break
    display=title.upper()
    while draw.textlength(display,font=font)>992:display=display[:-2]+'…'
    draw.rounded_rectangle((45,698,1035,1205),radius=28,fill='#210d0b',outline='#e8b959',width=9)
    for txt,ft,y,colour in [(display,font,755,'#ffdea0'),('E P I S O D E',label,850,'#ffdea0'),(str(number),big,1030,'#fff0c1')]:
        draw.text((540,y),txt,font=ft,anchor='mm',fill=colour)
    im.save(dest,quality=93,optimize=True)


def render_hybrid_reel(movie, dest, reel, has_audio):
    cmd=['ffmpeg','-nostdin','-v','error','-y','-filter_complex_threads','1']
    for seg in reel['segments']:
        cmd += ['-ss',str(seg['start']),'-t',str(seg['end']-seg['start']),'-threads','1','-i',str(movie)]
    filters=[]; inputs=[]
    for i,seg in enumerate(reel['segments']):
        length=seg['end']-seg['start']
        filters.append(f'[{i}:v:0]scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30,format=yuv420p,setpts=PTS-STARTPTS[v{i}]')
        if has_audio:filters.append(f'[{i}:a:0]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=duration={length},asetpts=PTS-STARTPTS[a{i}]')
        else:filters.append(f'anullsrc=r=48000:cl=stereo,atrim=duration={length},asetpts=PTS-STARTPTS[a{i}]')
        inputs.append(f'[v{i}][a{i}]')
    filters.append(''.join(inputs)+f'concat=n={len(inputs)}:v=1:a=1[v][a]')
    cmd += ['-filter_complex',';'.join(filters),'-map','[v]','-map','[a]','-c:v','libx264','-preset','veryfast','-crf','18','-threads','2','-c:a','aac','-b:a','192k','-movflags','+faststart',str(dest)]
    run(cmd)
    v,a,duration=probe(dest)
    if not (a and v['width']==1080 and v['height']==1920 and duration<180 and abs(duration-reel['duration'])<=.5):
        raise ValueError('Rendered reel did not pass duration or format checks.')
    return round(duration,3)


def metadata(title, rows, durations):
    elapsed, chapters = 0, []
    for row, duration in zip(rows, durations):
        seconds = int(elapsed)
        stamp = f'{seconds//3600}:{seconds//60%60:02}:{seconds%60:02}' if seconds >= 3600 else f'{seconds//60:02}:{seconds%60:02}'
        chapters.append(f"{stamp} Episode {row['number']}")
        elapsed += duration
    description = f'{title} — the complete episode compilation from Dexy Studios. Watch the story in order, from beginning to end.\n\n' + '\n'.join(chapters)
    return {'title': (title + ' | Full Movie | Dexy Studios')[:100],
            'description': description[:5000], 'tags': [title[:100], 'Dexy Studios', 'Full Movie', 'African cinema', 'Nollywood']}


def thumbnail(movie, dest, title):
    run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-ss', '0.5', '-i', str(movie), '-frames:v', '1',
         '-vf', 'scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2',
         '-q:v', '3', str(dest)], 60)
    with Image.open(dest) as source:
        im = source.convert('RGB')
    draw = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype('DejaVuSans-Bold.ttf', 48)
        small = ImageFont.truetype('DejaVuSans-Bold.ttf', 25)
    except OSError:
        font = ImageFont.load_default(size=48)
        small = ImageFont.load_default(size=25)
    text = title[:75]
    while draw.textlength(text, font=font) > 1180:
        text = text[:-2] + '…'
    draw.rectangle((0, 545, 1280, 720), fill='#15151d')
    draw.text((45, 561), 'DEXY STUDIOS  /  FULL MOVIE', font=small, fill='#d1ff65')
    draw.text((45, 606), text, font=font, fill='white')
    im.save(dest, quality=90, optimize=True)


def youtube_token():
    client, secret, refresh, expected = env('DEXY_YT_CLIENT_ID', 'DEXY_YT_CLIENT_SECRET', 'DEXY_YT_REFRESH_TOKEN', 'DEXY_YT_CHANNEL_ID')
    data = http('POST', 'https://oauth2.googleapis.com/token', data={'client_id':client,'client_secret':secret,'refresh_token':refresh,'grant_type':'refresh_token'}).json()
    token = data['access_token']
    headers = {'Authorization': 'Bearer '+token}
    channels = http('GET', YT+'channels', params={'part':'snippet','mine':'true'}, headers=headers).json().get('items', [])
    if expected not in [c.get('id') for c in channels]:
        raise ValueError('YouTube authorization does not match the configured channel.')
    return headers


def upload_private(movie, meta, made_for_kids, synthetic, progress, on_id):
    headers = youtube_token()
    size = movie.stat().st_size
    body = {'snippet': dict(meta, categoryId='1'), 'status': {'privacyStatus':'private',
            'selfDeclaredMadeForKids': made_for_kids, 'containsSyntheticMedia': synthetic}}
    reply = http('POST', 'https://www.googleapis.com/upload/youtube/v3/videos',
                 params={'uploadType':'resumable','part':'snippet,status','notifySubscribers':'false'},
                 headers=dict(headers, **{'X-Upload-Content-Length':str(size),'X-Upload-Content-Type':'video/mp4'}), json=body)
    uri = reply.headers.get('Location','')
    if urlsplit(uri).scheme != 'https' or urlsplit(uri).hostname not in ('www.googleapis.com','youtube.googleapis.com'):
        raise ValueError('YouTube returned an invalid upload session.')
    offset = 0
    with movie.open('rb') as f:
        while offset < size:
            f.seek(offset)
            data = f.read(min(CHUNK, size-offset))
            r = requests.put(uri, data=data, headers=dict(headers, **{'Content-Type':'video/mp4',
                 'Content-Range':f'bytes {offset}-{offset+len(data)-1}/{size}'}), timeout=(15,120), allow_redirects=False)
            if r.status_code in (200,201):
                ident = r.json()['id']
                on_id(ident)  # persist immediately; never retry uncertain upload as a new video
                return ident
            match = re.fullmatch(r'bytes=0-(\d+)',r.headers.get('Range',''))
            new = int(match[1])+1 if match else 0
            if r.status_code != 308 or not offset < new < size:
                raise ValueError('Upload did not complete. Check YouTube Studio before retrying.')
            offset = new
            progress(f'Uploading privately: {offset*100//size}%')
    raise ValueError('Upload completion could not be verified.')


def set_thumbnail(ident, path):
    with path.open('rb') as f:
        http('POST','https://www.googleapis.com/upload/youtube/v3/thumbnails/set',params={'videoId':ident,'uploadType':'media'},
             headers=dict(youtube_token(), **{'Content-Type':'image/jpeg'}), data=f)


def publish(ident):
    headers = youtube_token()
    row = http('GET',YT+'videos',params={'part':'status,snippet','id':ident},headers=headers).json().get('items',[])
    if len(row)!=1 or row[0]['snippet']['channelId'] != os.environ['DEXY_YT_CHANNEL_ID']:
        raise ValueError('YouTube could not verify ownership of this uploaded video.')
    status = row[0]['status']
    if status.get('uploadStatus') != 'processed':
        raise ValueError('YouTube is still processing the movie. Try publishing later.')
    if status.get('privacyStatus') == 'public':
        return
    if status.get('privacyStatus') != 'private':
        raise ValueError('Unexpected video visibility. Review it in YouTube Studio.')
    new = {k:status[k] for k in ('selfDeclaredMadeForKids','containsSyntheticMedia','license','embeddable','publicStatsViewable') if k in status}
    new['privacyStatus'] = 'public'
    result = http('PUT',YT+'videos',params={'part':'status'},headers=headers,json={'id':ident,'status':new}).json()
    if result.get('status',{}).get('privacyStatus')!='public':
        raise ValueError('YouTube has not confirmed public visibility. Check API audit requirements or YouTube Studio.')


class Publisher:
    def __init__(self, base, library, resolve):
        self.base = Path(base)
        self.library = library
        self.resolve = resolve
        self.lock = threading.RLock()
        self.active = set()

    def folder(self, ident):
        if not re.fullmatch(r'[a-f0-9]{32}',str(ident)):
            raise ValueError('Invalid publishing job.')
        p = self.base / ident
        if not p.is_dir() or p.is_symlink():
            raise ValueError('Publishing job not found.')
        return p

    def save(self, p, job):
        with self.lock:
            tmp = p/'job.tmp'
            tmp.write_text(json.dumps(job, ensure_ascii=False))
            tmp.replace(p/'job.json')

    def read(self, p):
        with self.lock:
            job = json.loads((p/'job.json').read_text())
            if job['state'] in ('assembling','uploading','publishing','hybrid_rendering') and p.name not in self.active:
                job['state'] = {'assembling':'failed','uploading':'upload_uncertain','publishing':'private','hybrid_rendering':'ready'}[job['state']]
                job['message'] = 'Job interrupted by server restart. Review the current result before continuing.'
                self.save(p,job)
            return job

    def jobs(self):
        if not self.base.exists(): return []
        return sorted([self.read(p) for p in self.base.iterdir() if p.is_dir() and not p.is_symlink() and (p/'job.json').is_file()],key=lambda j:j['created'],reverse=True)

    def scan(self, title, use_facebook):
        title = str(title).strip()
        if not 2 <= len(title) <= 100:
            raise ValueError('Enter the movie title (2–100 characters).')
        term = normalized(title)
        rows, warnings = [], []
        for asset in self.library():
            if asset.get('archived') or Path(asset['name']).suffix.lower() not in VIDEO_EXT: continue
            if term not in normalized(asset['name']) and term not in normalized(asset['project']): continue
            rows.append({'source':'library','project':asset['project'],'file':asset['name'],
                         'label':asset['project']+' / '+asset['name'], 'number':episode(asset['name'])})
        if use_facebook and all(os.getenv(x) for x in ('DEXY_FB_PAGE_TOKEN','DEXY_FB_GRAPH_VERSION','DEXY_FB_PAGE_ID')):
            videos, warnings = facebook_catalog()
            rows += [{'source':'facebook','id':r['id'],'label':r['label'],'number':episode(r['label'])}
                     for r in videos if term in normalized(r['label'])]
        elif use_facebook:
            warnings.append('Facebook is not configured. Showing Studio Library originals only.')
        if len(rows)>500:
            warnings.append('Too many matching files; refine the movie title.')
            rows=rows[:500]
        self.base.mkdir(mode=0o700,parents=True,exist_ok=True)
        p=self.base/uuid.uuid4().hex; p.mkdir(mode=0o700)
        job={'id':p.name,'title':title,'created':time.time(),'state':'scanned','candidates':rows,'warnings':warnings,'message':'Review episode numbers and sources.'}
        self.save(p,job)
        return job

    def register_finished(self, ident, source, title, supplied_metadata, quality):
        """Idempotently stage an already assembled AutoFilm movie for review, never upload."""
        if not re.fullmatch(r'[a-f0-9]{32}',str(ident)):raise ValueError('Invalid AutoFilm production identifier.')
        source=Path(source)
        if not source.is_file() or source.is_symlink():raise ValueError('Finished movie unavailable.')
        with self.lock:
            self.base.mkdir(mode=0o700,parents=True,exist_ok=True)
            folder=self.base/ident
            if folder.is_symlink():raise ValueError('Invalid publishing folder.')
            folder.mkdir(mode=0o700,exist_ok=True)
            if (folder/'job.json').is_file():
                existing=self.read(folder)
                if existing.get('autofilm_id')!=ident:raise ValueError('Publishing identifier conflict.')
                return ident
            dest=folder/'movie.mp4';tmp=folder/'movie.part.mp4'
            if not dest.exists():
                tmp.unlink(missing_ok=True)
                try:
                    try:os.link(source,tmp)
                    except OSError:
                        disk_check(folder,source.stat().st_size);shutil.copyfile(source,tmp)
                    if abs(probe(tmp)[2]-probe(source)[2])>.25:raise ValueError('Movie copy duration mismatch.')
                    tmp.replace(dest)
                finally:tmp.unlink(missing_ok=True)
            duration=probe(dest)[2]
            cover=folder/'thumbnail.jpg'
            if not cover.exists():thumbnail(dest,cover,str(title)[:100])
            tags=supplied_metadata.get('tags',[])
            tags=[str(x)[:60] for x in tags if isinstance(x,str)][:7]
            job={'id':ident,'autofilm_id':ident,'title':str(title)[:100],'created':time.time(),'state':'ready','candidates':[],'selected':[],'warnings':[],'message':'AutoFilm movie ready for review. Nothing uploaded or publicly posted.','quality':quality,'duration':duration,'metadata':{'title':str(supplied_metadata.get('title') or title)[:100],'description':str(supplied_metadata.get('description',''))[:3500],'tags':tags}}
            self.save(folder,job)
            return ident

    def start(self,p,job,fn,state):
        if self.active:
            raise ValueError('Another AutoPublisher job is running. Please wait.')
        job['state']=state
        self.active.add(p.name)
        self.save(p,job)
        def work():
            try:
                fn(p,job)
            except Exception as exc:
                # Avoid leaking source URLs or credentials in provider exceptions.
                job['state'] = {'assembling':'failed','uploading':'upload_uncertain','publishing':'private','hybrid_rendering':'ready'}[state]
                job['message'] = {'assembling':'Assembly failed. Check media files, source permissions and disk space; originals are unchanged.',
                                  'uploading':'Upload or thumbnail failed. Check YouTube Studio before attempting another upload.',
                                  'publishing':'Publishing failed or is still processing. Review the private upload in YouTube Studio.',
                                  'hybrid_rendering':'Hybrid render failed. The source movie and previous successful reel exports are unchanged.'}[state]
                if isinstance(exc,ValueError) and str(exc).startswith(('Not enough disk space','Media processing failed','Assembly duration','Facebook did not','YouTube is still processing','YouTube authorization','Configure ')):
                    job['message']=str(exc)
                if state=='uploading' and job.get('youtube_id'):
                    job['state']='private'
                    job['message']='Private video uploaded; thumbnail upload could not be confirmed. Review or set the thumbnail in YouTube Studio before publishing.'
                self.save(p,job)
            finally:
                with self.lock:self.active.discard(p.name)
        threading.Thread(target=work,daemon=True).start()
        return job

    def action(self, action, body):
        if action=='scan': return self.scan(body.get('title',''),body.get('facebook') is True)
        with self.lock:
            p=self.folder(body.get('id')); job=self.read(p)
            if p.name in self.active:raise ValueError('This job is running.')
            if action=='assemble':
                if job['state'] not in ('scanned','failed'):raise ValueError('This plan cannot be assembled again.')
                selection=body.get('selection')
                if not isinstance(selection,list) or not 2<=len(selection)<=150:raise ValueError('Select 2–150 episodes.')
                selected=[]
                for x in selection:
                    idx,n=x.get('index'),x.get('number')
                    if type(idx)!=int or not 0<=idx<len(job['candidates']) or type(n)!=int or not 1<=n<=999:
                        raise ValueError('Invalid episode selection.')
                    selected.append(dict(job['candidates'][idx],number=n,index=idx))
                selected.sort(key=lambda x:x['number'])
                nums=[x['number'] for x in selected]
                expected=body.get('expected_count')
                if type(expected)!=int or not 2<=expected<=150 or nums!=list(range(1,expected+1)) or len({x['index'] for x in selected})!=len(nums):
                    raise ValueError('Select exactly one source per episode, numbered consecutively from 1.')
                if body.get('confirm') is not True:raise ValueError('Confirm the episode list before assembling.')
                job['selected']=selected
                return self.start(p,job,self.build,'assembling')
            if action=='hybrid-validate':
                if job['state']!='ready':raise ValueError('Assemble the source movie first.')
                return validate_hybrid_plan(body.get('plan'),job,probe(p/'movie.mp4')[2])
            if action=='hybrid-render':
                if job['state']!='ready' or body.get('confirm') is not True:raise ValueError('Review and explicitly approve the edit plan before rendering.')
                job['hybrid_pending']=validate_hybrid_plan(body.get('plan'),job,probe(p/'movie.mp4')[2])
                job['message']='Preparing approved hybrid reel render.'
                return self.start(p,job,self.build_hybrid,'hybrid_rendering')
            if action=='upload':
                if job['state']!='ready' or body.get('confirm') is not True:raise ValueError('Review and approve the movie before private upload.')
                if type(body.get('kids')) is not bool or type(body.get('synthetic')) is not bool:
                    raise ValueError('Confirm YouTube audience and synthetic-content settings.')
                title,desc,tags=body.get('title'),body.get('description'),body.get('tags')
                if not isinstance(title,str) or not 1<=len(title)<=100 or not isinstance(desc,str) or len(desc)>5000 or not isinstance(tags,list) or any(not isinstance(t,str) for t in tags) or sum(len(t)+2 for t in tags)>500:
                    raise ValueError('Invalid YouTube metadata.')
                job.update(metadata={'title':title,'description':desc,'tags':tags},kids=body['kids'],synthetic=body['synthetic'])
                return self.start(p,job,self.upload,'uploading')
            if action=='publish':
                if job['state']!='private' or body.get('confirm') is not True or body.get('youtube_id')!=job.get('youtube_id'):
                    raise ValueError('Explicit approval of this specific private YouTube video is required.')
                return self.start(p,job,self.make_public,'publishing')
            raise ValueError('Unknown AutoPublisher action.')

    def progress(self,p,job,message):
        job['message']=message;self.save(p,job)

    def build(self,p,job):
        paths=[]
        try:
            for i,row in enumerate(job['selected']):
                self.progress(p,job,f"Retrieving episode {row['number']} of {len(job['selected'])}")
                if row['source']=='library':
                    src=self.resolve(row['project'],row['file'])
                    dest=p/f'episode-{i:03}{src.suffix.lower()}'
                    disk_check(p,src.stat().st_size)
                    shutil.copyfile(src,dest)
                else:
                    dest=p/f'episode-{i:03}.mp4'
                    download_video(row['id'],dest)
                paths.append(dest)
            self.progress(p,job,'Assembling full movie')
            mode,durations=assemble(paths,p,lambda s:self.progress(p,job,s))
            thumbnail(p/'movie.mp4',p/'thumbnail.jpg',job['title'])
            job.update(state='ready',message='Movie ready for review.',quality=mode,duration=sum(durations),metadata=metadata(job['title'],job['selected'],durations))
            self.save(p,job)
        except Exception:
            (p/'movie.mp4').unlink(missing_ok=True)
            (p/'thumbnail.jpg').unlink(missing_ok=True)
            raise
        finally:
            for f in p.iterdir():
                if f.name.startswith(('episode-','normalized-')) or f.name=='concat.txt':
                    f.unlink(missing_ok=True)

    def build_hybrid(self,p,job):
        plan=job['hybrid_pending']; movie=p/'movie.mp4'; _,audio,duration=probe(movie)
        plan=validate_hybrid_plan(plan,job,duration)
        name='hybrid-'+uuid.uuid4().hex; folder=p/name; folder.mkdir(mode=0o700)
        try:
            for i,reel in enumerate(plan['reels']):
                self.progress(p,job,f'Rendering reel {i+1} of {len(plan["reels"])} (episode {reel["number"]})')
                disk_check(folder,max(movie.stat().st_size,128*1024*1024))
                base=f'episode-{reel["number"]:03d}'
                reel['video']=base+'.mp4'; reel['cover']=base+'.jpg'
                reel['rendered_duration']=render_hybrid_reel(movie,folder/reel['video'],reel,bool(audio))
                hybrid_cover(movie,folder/reel['cover'],job['title'],reel['number'],reel['cover_time'])
                (folder/(base+'.txt')).write_text(reel['caption'],encoding='utf-8')
            (folder/'edit-plan.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2))
            job.update(state='ready',message='Hybrid reels ready for review. Nothing has been published.',hybrid={'folder':name,'plan':plan})
            job.pop('hybrid_pending',None);self.save(p,job)
        except Exception:
            shutil.rmtree(folder,ignore_errors=True)
            raise

    def hybrid_media(self,p,job,file):
        result=job.get('hybrid') or {}; folder=result.get('folder','')
        allowed={'edit-plan.json'}
        for reel in result.get('plan',{}).get('reels',[]):
            allowed.update((reel['video'],reel['cover'],f'episode-{reel["number"]:03d}.txt'))
        if not re.fullmatch(r'hybrid-[a-f0-9]{32}',folder) or file not in allowed:
            raise ValueError('Hybrid export not found.')
        path=p/folder/file
        if path.is_symlink() or path.parent.is_symlink() or not path.is_file():raise ValueError('Hybrid export not found.')
        return path

    def upload(self,p,job):
        def receipt(ident):
            job['youtube_id']=ident;self.save(p,job)
        ident=upload_private(p/'movie.mp4',job['metadata'],job['kids'],job['synthetic'],lambda s:self.progress(p,job,s),receipt)
        set_thumbnail(ident,p/'thumbnail.jpg')
        job.update(state='private',message='Private upload complete. Review it on YouTube before approving public visibility.')
        self.save(p,job)

    def make_public(self,p,job):
        publish(job['youtube_id'])
        job.update(state='published',message='YouTube confirmed public visibility.')
        self.save(p,job)
