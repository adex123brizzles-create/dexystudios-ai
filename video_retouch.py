"""Non-destructive, timestamp-scoped Runway Aleph edits. No network during review."""
import json, math, os, re, secrets, subprocess, threading, time, shutil
from pathlib import Path
from fractions import Fraction
from decimal import Decimal, ROUND_CEILING

RATE=Decimal("0.28")
LOCK=threading.RLock()
RUNNING=set()

def run(args, timeout=1800):
    binary=os.environ.get("FFMPEG_BINARY") or shutil.which("ffmpeg")
    if not binary:
        import imageio_ffmpeg
        binary=imageio_ffmpeg.get_ffmpeg_exe()
    p=subprocess.run([binary,"-hide_banner","-loglevel","error","-nostdin","-y",*map(str,args)],capture_output=True,timeout=timeout)
    if p.returncode: raise ValueError("Video processing failed. The original is unchanged.")

def probe(path):
    p=subprocess.run(["ffprobe","-v","error","-show_streams","-show_format","-of","json",str(path)],capture_output=True,timeout=30,check=True)
    data=json.loads(p.stdout); v=next(s for s in data["streams"] if s["codec_type"]=="video")
    fps=Fraction(v["avg_frame_rate"]); duration=float(v.get("duration",data["format"]["duration"]))
    n=int(v.get("nb_frames") or round(duration*float(fps)))
    if not (0<fps<=30 and n>0 and int(v["width"])<=1920 and int(v["height"])<=1920 and min(int(v["width"]),int(v["height"]))<=1080):raise ValueError("Choose a video at up to 1080p and 30 fps.")
    if any(s.get("rotation",0) for s in v.get("side_data_list",[])):raise ValueError("Normalize rotated video before retouching.")
    return {"fps":str(fps),"frames":n,"width":int(v["width"]),"height":int(v["height"]),"audio":any(s["codec_type"]=="audio" for s in data["streams"])}

def fingerprint(path):
    st=path.stat();return [st.st_size,st.st_mtime_ns]

def plan(source,start,end,prompt,reference=None):
    if not isinstance(prompt,str) or not 1<=len(prompt.strip())<=1000:raise ValueError("Enter an edit instruction of up to 1,000 characters.")
    m=probe(source);fps=Fraction(m["fps"])
    try:
        start,end=float(start),float(end)
        if not math.isfinite(start) or not math.isfinite(end):raise ValueError()
        a,b=round(start*fps),round(end*fps)
    except (ValueError,TypeError,OverflowError):raise ValueError("Enter valid start and end seconds.")
    d=Fraction(b-a,1)/fps
    if not (0<=a<b<=m["frames"] and 2<=d<=30):raise ValueError("Select a 2–30 second interval within the source.")
    if reference and reference.suffix.lower() not in (".png",".jpg",".jpeg",".webp"):raise ValueError("Select an edited first-frame image.")
    return {"source":source.name,"source_version":fingerprint(source),"start_frame":a,"end_frame":b,"start":float(a/fps),"end":float(b/fps),"seconds":float(d),"estimate_usd":float((Decimal(d.numerator)/Decimal(d.denominator)*RATE).quantize(Decimal(".01"),rounding=ROUND_CEILING)),"prompt":prompt.strip(),"reference":reference.name if reference else None,"reference_version":fingerprint(reference) if reference else None,**m}

def root(p):
    d=p/".retouch";d.mkdir(exist_ok=True);return d

def read(p,id):
    if not isinstance(id,str) or not re.fullmatch(r"[a-f0-9]{32}",id):raise ValueError("Invalid retouch request.")
    path=root(p)/id/"job.json"
    if not path.is_file():raise ValueError("Retouch job not found.")
    return json.loads(path.read_text())

def write(p,j):
    d=root(p)/j["id"];d.mkdir(exist_ok=True)
    tmp=d/"job.tmp";tmp.write_text(json.dumps(j));tmp.replace(d/"job.json")

def get_source(p,j):
    s=p/"Media"/j["source"]
    if not s.is_file() or s.is_symlink() or fingerprint(s)!=j["source_version"]:raise ValueError("The original has changed. Create a new retouch review.")
    return s

def create(p,source,b,ref=None):
    j=plan(source,b.get("start"),b.get("end"),b.get("prompt"),ref);j.update(id=secrets.token_hex(16),state="review",model="aleph2",created=time.time());write(p,j);return j

def launch(p,j,key):
    from runwayml import RunwayML
    client=RunwayML(api_key=key)
    source=get_source(p,j)
    folder=root(p)/j["id"]; excerpt=folder/"excerpt.mp4"
    a,b=j["start_frame"],j["end_frame"]; fps=Fraction(j["fps"])
    run(["-ss",float(a/fps),"-i",source,"-frames:v",b-a,"-map","0:v:0","-an","-c:v","libx264","-preset","fast","-crf","16","-pix_fmt","yuv420p",excerpt])
    if probe(excerpt)["frames"]!=b-a:raise ValueError("Could not extract the exact requested frames.")
    args={"model":"aleph2","video_uri":client.uploads.create_ephemeral(file=excerpt).uri,"prompt_text":j["prompt"]}
    if j["reference"]:
        ref=p/"Media"/j["reference"]
        if not ref.is_file() or ref.is_symlink() or fingerprint(ref)!=j["reference_version"]:raise ValueError("The approved keyframe has changed.")
        args["keyframes"]=[{"uri":client.uploads.create_ephemeral(file=ref).uri,"at":0}]
    # Persist submission intent before requesting paid generation. Never retry ambiguous requests.
    j["state"]="submitting";write(p,j)
    result=client.with_options(max_retries=0).video_to_video.create(**args)
    j.update(state="rendering",task_id=result.id);write(p,j)
    return client

def collect(p,j,client):
    import requests
    from runwayml import RunwayML
    folder=root(p)/j["id"]
    deadline=time.monotonic()+900
    while time.monotonic()<deadline:
        task=client.tasks.retrieve(j["task_id"])
        status=str(task.status)
        if status=="SUCCEEDED":
            url=task.output[0]
            if not isinstance(url,str) or not url.startswith("https://"):raise ValueError("Provider did not return a valid video.")
            path=folder/"edited.mp4"
            with requests.get(url,stream=True,timeout=(15,120)) as r:
                r.raise_for_status(); size=0
                with path.open("wb") as f:
                    for part in r.iter_content(256*1024):
                        size+=len(part)
                        if size>200*1024*1024:raise ValueError("Provider output is too large.")
                        f.write(part)
            m=probe(path); expected=j["end_frame"]-j["start_frame"]; frames=round(m["frames"]/float(Fraction(m["fps"]))*float(Fraction(j["fps"])))
            if (m["width"],m["height"])!=(j["width"],j["height"]) or abs(frames-expected)>2:raise ValueError("The edited output does not match the selected duration or geometry. No replacement was made.")
            j["state"]="preview";write(p,j);return
        if status in ("FAILED","CANCELED","CANCELLED"): j.update(state="failed",error="Runway did not complete this edit. The original is unchanged.");write(p,j);return
        time.sleep(8)
    j.update(state="rendering",error="Still rendering. Resume status later; do not resubmit.");write(p,j)

def worker(p,id,key,resume=False):
    j=read(p,id)
    try:
        if resume:
            from runwayml import RunwayML
            client=RunwayML(api_key=key)
        else: client=launch(p,j,key)
        collect(p,j,client)
    except Exception:
        if j.get("state")=="submitting":j.update(state="uncertain",error="Submission outcome unknown. Check the Runway dashboard before starting another paid edit.")
        elif j.get("task_id"):j.update(state="rendering",error="Provider status or download interrupted. Resume the known task without another charge.")
        else:j.update(state="failed",error="Could not prepare or submit the edit. Check the Runway key, credit balance and source.")
        write(p,j)
    finally:
        with LOCK:RUNNING.discard((str(p),id))

def start(p,id,key,resume=False):
    if not key:raise ValueError("Connect your Runway API key in Settings first.")
    with LOCK:
        j=read(p,id);ident=(str(p),id)
        if ident in RUNNING:return j
        if resume:
            if j["state"]!="rendering" or not j.get("task_id"):raise ValueError("No known provider task to resume.")
        elif j["state"]!="review":return j
        if not resume:j["state"]="preparing";write(p,j)
        RUNNING.add(ident);threading.Thread(target=worker,args=(p,id,key,resume),daemon=True).start();return j

def splice(p,j):
    source=get_source(p,j);edited=root(p)/j["id"]/"edited.mp4"
    if not edited.is_file():raise ValueError("Approved preview missing.")
    a,b,n=j["start_frame"],j["end_frame"],j["frames"];fps=j["fps"]
    pieces=[]; filters=[]
    if a:filters.append(f"[0:v]trim=end_frame={a},setpts=PTS-STARTPTS,setsar=1[v0]");pieces.append("[v0]")
    filters.append(f"[1:v]fps={fps},tpad=stop_mode=clone:stop_duration=0.1,trim=end_frame={b-a},setpts=PTS-STARTPTS,setsar=1[ve]");pieces.append("[ve]")
    if b<n:filters.append(f"[0:v]trim=start_frame={b},setpts=PTS-STARTPTS,setsar=1[v2]");pieces.append("[v2]")
    filters.append("".join(pieces)+f"concat=n={len(pieces)}:v=1:a=0[v]")
    out=p/"Media"/f"retouched_{j['id'][:12]}.mp4";temp=out.with_suffix(".part.mp4")
    try:
        run(["-i",source,"-i",edited,"-filter_complex",";".join(filters),"-map","[v]","-map","0:a:0?","-r",fps,"-fps_mode","cfr","-frames:v",n,"-c:v","libx264","-preset","fast","-crf","16","-pix_fmt","yuv420p","-c:a","copy","-movflags","+faststart",temp])
        if probe(temp)["frames"]!=n:raise ValueError("Frame count changed. The original is unchanged.")
        temp.replace(out);j.update(state="finished",output=out.name);write(p,j)
    finally:temp.unlink(missing_ok=True)

def join_worker(p,id):
    j=read(p,id)
    try:splice(p,j)
    except Exception:j.update(state="preview",error="Rejoining failed. Original movie and AI preview remain intact.");write(p,j)
    finally:
        with LOCK:RUNNING.discard((str(p),id))

def join(p,id):
    with LOCK:
        j=read(p,id); ident=(str(p),id)
        if ident in RUNNING or j["state"]=="finished":return j
        if j["state"]!="preview":raise ValueError("Review the AI preview first.")
        j.update(state="joining");write(p,j);RUNNING.add(ident)
        threading.Thread(target=join_worker,args=(p,id),daemon=True).start();return j

def status(p,id=None):
    with LOCK:return _status(p,id)
def _status(p,id):
    j=read(p,id) if id else latest(p)
    if j and (str(p),j["id"]) not in RUNNING:
        if j["state"]=="submitting":j.update(state="uncertain",error="Submission outcome unknown. Check Runway before retrying.");write(p,j)
        elif j["state"]=="preparing":j.update(state="review",error="Preparation interrupted before paid submission.");write(p,j)
        elif j["state"]=="joining":j.update(state="preview",error="Local rejoin interrupted. Preview is retained.");write(p,j)
    return j

def latest(p):
    paths=sorted(root(p).glob("*/job.json"),key=lambda x:x.stat().st_mtime,reverse=True)
    return read(p,paths[0].parent.name) if paths else None
