import json, re, shutil, time, os
from pathlib import Path
import streamlit as st
import engine as e

st.set_page_config(page_title='Dexy Studios AI',page_icon='🎬',layout='wide',initial_sidebar_state='auto')
st.markdown('''<style>.block-container{padding-top:2rem;max-width:1260px} [data-testid="stSidebar"]{border-right:1px solid #394154} div[data-testid="stMetric"]{border:1px solid #394154;border-radius:12px;padding:12px}</style>''',unsafe_allow_html=True)
ROOT=Path(os.environ.get('DEXY_DATA_DIR',str(Path.home()/'Dexy_Studios_Projects'))); ROOT.mkdir(parents=True,exist_ok=True)
s=st.session_state
if s.pop('reset_deleted_project',False):
    for k in list(s):
        if k not in ('argo_secret','ai_secret'): del s[k]
    s['storage_notice']='Project deleted from the studio.'
for k,v in {'refs':[], 'plan':None,'plan_assets':[], 'result':[], 'transcripts':{}, 'usage':{}, 'job':'', 'analysis':'','messages':[]}.items():
    if k not in s:s[k]=v
with st.sidebar:
    st.title('DEXY STUDIOS')
    st.caption('AI production assistant • Web 2.5')
    projects=sorted(p.name for p in ROOT.iterdir() if p.is_dir() and not p.is_symlink()); projects=projects or ['My Movie']
    if s.get('next_project') in projects: s['selected_project']=s.pop('next_project')
    project=st.selectbox('Movie project',projects,key='selected_project')
    new=st.text_input('New project name')
    if st.button('Create project') and new.strip():
        name=re.sub(r'[^a-zA-Z0-9 _-]','_',new).strip()[:70]
        if name: (ROOT/name).mkdir(exist_ok=True); s['next_project']=name; st.rerun()
    project_dir=ROOT/project; project_dir.mkdir(exist_ok=True)
    if s.get('active_project')!=project:
        for k,v in {'refs':[],'plan':None,'plan_assets':[],'result':[],'transcripts':{},'usage':{},'analysis':'','messages':[],'job':''}.items():s[k]=v
        s.active_project=project
    folder=project_dir/'Media'; folder.mkdir(exist_ok=True)
    voice_dir=project_dir/'Voices'; voice_dir.mkdir(exist_ok=True)
    st.divider(); st.subheader('API connections')
    argo=os.environ.get('ARGOLINK_API_KEY','')
    if argo: st.success('ArgoLink key configured on server')
    else: argo=st.text_input('ArgoLink API key',type='password',key='argo_secret')
    ai=os.environ.get('OPENAI_API_KEY','')
    if ai: st.success('OpenAI key configured on server')
    else: ai=st.text_input('OpenAI API key (optional)',type='password',key='ai_secret')
    model=st.text_input('Analysis model',value='gpt-6.2-sol',help='Use an image-capable model available to your OpenAI API account.')
    st.caption('Keys entered here stay in this browser session on the server. Optional hosting secrets stay on the server and work across devices. API calls cost credits; editing uses your hosting resources.')
    st.markdown('[OpenAI API keys](https://platform.openai.com/api-keys) · [ArgoLink model prices](https://argolink.io/en/models)')
    used=sum(f.stat().st_size for f in ROOT.rglob('*') if f.is_file())
    disk=shutil.disk_usage(ROOT)
    st.caption(f'All projects: {used/10**9:.2f} GB stored. Download backups regularly.')
    st.caption(f'Filesystem free space: {disk.free/10**9:.2f} GB')
    st.progress(min(1.,disk.used/disk.total),text=f'Filesystem: {disk.used/disk.total:.0%} used')

def assets():return sorted([p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in e.VIDEO|e.IMAGE],key=lambda p:p.stat().st_mtime,reverse=True)
def add_refs(paths):
    s.refs=list(dict.fromkeys([*s.refs,*[str(p) for p in paths if Path(p).suffix.lower() in e.IMAGE]]))[:9]
def show(p):
    p=Path(p)
    if p.suffix.lower() in e.VIDEO:st.video(str(p))
    else:st.image(str(p),width=420)
def error(exc):
    msg=str(exc)
    for key in (argo,ai):
        if key:msg=msg.replace(key,'[redacted]')
    # request exceptions may include signed URLs; avoid printing them
    msg=re.sub(r'https?://\S+','[URL redacted]',msg)
    st.error(msg[:1800])
def run_action(plan,paths):
    try:
        with st.spinner('Processing local media…'):
            out=e.execute(plan,paths,folder)
        s.result=[str(p) for p in out]
        if plan.get('action')=='set_reference':add_refs(out)
        st.success('Saved '+str(len(out))+' result(s) in your project library.')
        for p in out:show(p)
    except Exception as ex:error(ex)

st.title('AI Production Studio')
st.caption(f'{project}  /  Video workbench   •   Private web workspace')
if not argo: st.info('Open the sidebar (top left on phones) to connect ArgoLink and optionally OpenAI.')
all_assets=assets(); vids=[p for p in all_assets if p.suffix.lower() in e.VIDEO]; imgs=[p for p in all_assets if p.suffix.lower() in e.IMAGE]
a,b,c=st.columns(3); a.metric('Videos',len(vids)); b.metric('Images / stills',len(imgs)); c.metric('Selected references',len(s.refs))
sections=['Media library','AI operator','Frame & edit tools','Character voices','ArgoLink generation','Extend video']
sections.append('Storage & deletion')
section=st.selectbox('Studio workspace',sections, key='workspace')
if s.get('storage_notice'): st.success(s.pop('storage_notice'))
if section=='Media library':
    st.subheader('Import media')
    uploaded=st.file_uploader('Select videos or images',type=[x[1:] for x in sorted(e.VIDEO|e.IMAGE)],accept_multiple_files=True)
    if st.button('Import to project',disabled=not uploaded):
        try:
            for f in uploaded:
                if f.size>100*1024*1024: raise ValueError('Each file must be 100 MiB or smaller.')
                p=e.unique(folder,Path(f.name).stem,Path(f.name).suffix.lower())
                with p.open('wb') as out:shutil.copyfileobj(f,out)
            st.rerun()
        except Exception as ex:error(ex)
    st.subheader('Project assets')
    if not all_assets:st.info('Import your first clip or image above.')
    else:
        p=st.selectbox('Preview asset',all_assets,format_func=lambda x:x.name)
        show(p)
        if p.suffix.lower() in e.IMAGE and st.button('Use this image as generation reference'):
            add_refs([p]);st.success('Reference selected. Open ArgoLink generation.')
        if st.checkbox('Prepare file for download',key='dl_'+project+'_'+p.name):
            st.download_button('Download selected asset',data=p.read_bytes(),file_name=p.name,mime='video/mp4' if p.suffix.lower()=='.mp4' else 'application/octet-stream')
        st.caption('Files are stored on the hosting disk. Download copies to your device and keep backups.')
if section=='AI operator':
    st.subheader('Give the AI a production task')
    st.write('Example: “Find a clear frame where Nicole is looking at Dexy and use it as my next reference.”')
    chosen=st.multiselect('Assets to inspect (first item is the editing target; selection order is join order)',all_assets,max_selections=4,format_func=lambda p:p.name,key='analysis_assets')
    n=st.select_slider('Sample frames per video',options=[4,8,12,16,24],value=12)
    audio=st.checkbox('Transcribe dialogue as well (additional paid OpenAI call)')
    command=st.text_area('Your instruction',placeholder='Compare these scenes for continuity, or extract a suitable still frame.',height=100)
    st.caption('Analysis sends sampled images and, if enabled, audio to OpenAI. Short actions can occur between samples. AI proposes edits; you approve them.')
    if st.button('Analyze / prepare action',type='primary',disabled=not(chosen and command.strip() and ai)):
        s.plan=None;s.analysis='';s.usage={};s.plan_assets=[]
        try:
            with st.spinner('Reading media and asking the AI…'):
                if audio:
                    for p in chosen:
                        if p.suffix.lower() in e.VIDEO and str(p) not in s.transcripts:s.transcripts[str(p)]=e.transcript(ai,p)
                plan,usage=e.analyze(ai,model,command,chosen,n,s.transcripts if audio else None)
            s.plan=plan;s.plan_assets=[str(p) for p in chosen];s.analysis=str(plan.get('message',''));s.usage=usage
            s.messages.append({'command':command,'message':s.analysis})
            with (project_dir/'analysis_log.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(s.messages[-1],ensure_ascii=False)+'\n')
        except Exception as ex:error(ex)
    if s.analysis:st.write(s.analysis)
    if s.usage:st.caption(f"API usage (latest analysis): {s.usage.get('input_tokens','?')} input / {s.usage.get('output_tokens','?')} output tokens; actual billing is in OpenAI dashboard.")
    if s.plan and s.plan.get('action') in {'extract_frame','extract_many','trim','crop','join','set_reference'}:
        st.subheader('Proposed local action')
        st.json({k:v for k,v in s.plan.items() if k!='message'})
        st.caption('Targets: '+', '.join(Path(x).name for x in s.plan_assets))
        if st.button('Approve and execute action',type='primary'):
            run_action(s.plan,s.plan_assets);s.plan=None
    if s.transcripts:
        with st.expander('Dialogue transcripts'):
            for p,t in s.transcripts.items():st.markdown('**'+Path(p).name+'**');st.write(t)
if section=='Frame & edit tools':
    st.subheader('Server-side editing — no API required')
    if not vids:st.info('Import a video to begin.')
    else:
        clip=st.selectbox('Video to edit',vids,format_func=lambda p:p.name,key='edit_clip')
        try:
            meta=e.info(clip);d=meta['duration'];st.caption(f"Duration {d:.2f} seconds · {meta['fps']:.2f} fps")
            show(clip)
            st.markdown('**Extract still frames**')
            t=st.number_input('Timestamp (seconds)',min_value=0.,max_value=float(d),value=0.,step=.1,key='time_'+clip.name)
            a,b,c=st.columns(3)
            for col,label,ts in [(a,'First frame',0),(b,'Frame at timestamp',t),(c,'Last usable frame',d)]:
                if col.button(label):run_action({'action':'extract_frame','time':ts},[clip])
            if st.button('Extract timestamp as reference'):run_action({'action':'set_reference','time':t},[clip])
            count=st.slider('Number of evenly spaced stills',1,24,5)
            if st.button('Extract multiple stills'):run_action({'action':'extract_many','count':count},[clip])
            st.divider();st.markdown('**Trim or crop**');st.caption('High-quality re-encoding (CRF 16); crop keeps source pixels rather than forcing 720p.')
            start=st.number_input('Trim start',0.,float(d),0.,step=.1,key='start_'+clip.name)
            end=st.number_input('Trim end',0.,float(d),float(d),step=.1,key='end_'+clip.name)
            if st.button('Save trimmed copy'):run_action({'action':'trim','start':start,'end':end},[clip])
            ratio=st.selectbox('Output crop ratio',['16:9','9:16','1:1'])
            if st.button('Save centre-cropped copy'):run_action({'action':'crop','ratio':ratio},[clip])
            st.divider();st.markdown('**Join clips**');st.caption('General joins re-encode at a canvas derived from the first clip. For no-recompression joining use Extend video.')
            paths=st.multiselect('Choose clips in playback order',vids,format_func=lambda p:p.name,key='join_paths')
            jr=st.selectbox('Joined output ratio',['16:9','9:16','1:1'])
            if st.button('Join selected videos',disabled=len(paths)<2):run_action({'action':'join','ratio':jr},paths)
        except Exception as ex:error(ex)
    if s.result:
        st.caption('Last results: '+', '.join(Path(p).name for p in s.result))
        for p in s.result:
            p=Path(p)
            if p.exists() and p.suffix.lower() in e.IMAGE:
                st.image(str(p),width=240)
                if st.button('Use '+p.name+' as reference',key='ref_'+p.name):add_refs([p]);st.success('Reference added.')
if section=='Character voices':
    st.subheader('Character voice library')
    st.caption('Extract a clean, single-speaker dialogue excerpt for future scenes. No AI API charge for extraction; your hosting resources are used.')
    st.info('Choose a section containing only the intended speaker. Noise reduction can reduce steady noise but cannot reliably remove music or other voices. Use voices you own or have permission to reuse.')
    if vids:
        vc=st.selectbox('Source clip',vids,format_func=lambda p:p.name,key='voice_clip')
        try:
            vi=e.info(vc); vd=vi['duration']; show(vc)
            if not vi['audio']:st.warning('This clip has no audio track.')
            elif vd<2:st.warning('Choose a clip at least 2 seconds long.')
            else:
                x,y=st.columns(2)
                vs=x.number_input('Voice start (seconds)',0.,float(vd),0.,step=.1,key='vs_'+vc.name)
                ve=y.number_input('Voice end (seconds)',0.,float(vd),min(10.,float(vd)),step=.1,key='ve_'+vc.name)
                character=st.text_input('Character / sample name',placeholder='Nicole - calm voice',key='voice_name')
                clean=st.checkbox('Reduce background noise and even out volume',value=False)
                st.caption(f'Selected duration: {ve-vs:.2f} seconds. Aim for 5–10 seconds of uninterrupted speech.')
                if st.button('Extract and save WAV sample',type='primary',disabled=not(character.strip() and 2<=ve-vs<=30)):
                    try:
                        out=e.unique(voice_dir,character.strip(),'.wav')
                        with st.spinner('Extracting voice locally…'):e.extract_voice(vc,vs,ve,out,clean)
                        st.success('Saved '+out.name);st.audio(str(out),format='audio/wav')
                    except Exception as ex:error(ex)
        except Exception as ex:error(ex)
    else:st.info('Import a clip into Media library first.')
    saved_voices=sorted(voice_dir.glob('*.wav'),key=lambda p:p.stat().st_mtime,reverse=True)
    st.markdown('**Saved voice samples**')
    if saved_voices:
        vp=st.selectbox('Listen to a saved sample',saved_voices,format_func=lambda p:p.name,key='voice_preview')
        st.audio(str(vp),format='audio/wav')
        try:st.caption(f'{e.voice_duration(vp):.2f} seconds · WAV · 24 kHz mono for extracted files')
        except Exception as ex:error(ex)
        st.download_button('Download WAV',data=vp.read_bytes(),file_name=vp.name,mime='audio/wav')
        st.caption('To reuse, select this saved sample in ArgoLink generation. Samples are stored in '+str(voice_dir))
    else:st.caption('No saved voices yet.')
if section=='ArgoLink generation':
    st.subheader('Generate from your own prompt')
    st.caption('Your prompt is sent unchanged. The assistant does not write or modify it.')
    gm=st.selectbox('ArgoLink video model',list(e.MODELS))
    a,b,c=st.columns(3)
    sec=a.selectbox('Duration (seconds)',list(range(4,31 if gm=='seedance-2.5' else 16)),index=1)
    res=b.selectbox('Resolution',list(e.MODELS[gm]))
    ratio=c.selectbox('Aspect ratio',['16:9','9:16','1:1'])
    mode=st.radio('Reference mode',['reference','first'],format_func=lambda x:'Character / scene references' if x=='reference' else 'Start from exact supplied first frame',horizontal=True)
    if mode=='first':st.caption('First-frame mode follows the reference image aspect ratio, overriding the ratio setting.')
    if st.button('Clear carried references'):s.refs=[];st.rerun()
    st.caption('Carried references: '+(', '.join(Path(p).name for p in s.refs) or 'None'))
    extra=st.multiselect('Additional reference images from library',imgs,format_func=lambda p:p.name)
    refs=list(dict.fromkeys([p for p in s.refs if Path(p).is_file()]+[str(p) for p in extra]))
    if refs:
        cols=st.columns(min(4,len(refs)))
        for i,p in enumerate(refs):cols[i%len(cols)].image(p,caption=Path(p).name)
    voice_options=sorted(voice_dir.glob('*.wav'),key=lambda p:p.name)
    audio_refs=st.multiselect('Character voice references (select in prompt order)',voice_options,format_func=lambda p:p.name,max_selections=10 if gm=='seedance-2.5' else 3,key='audio_refs_'+project+'_'+gm)
    voice_valid=True
    if audio_refs:
        for i,p in enumerate(audio_refs):
            st.write(f'@Audio {i+1} — {p.name}');st.audio(str(p),format='audio/wav')
        st.caption('Example: Let the character in @Image 1 speak using the voice in @Audio 1. Voice matching is approximate, not guaranteed.')
        try:e.validate_voice_refs(gm,audio_refs,refs,mode)
        except Exception as ex:voice_valid=False;error(ex)
    prompt=st.text_area('Paste your finished scene prompt',height=170)
    rate=e.MODELS[gm][res]
    st.caption(f'Indicative generation cost: ${rate*sec:.3f} USD at published rate; actual charge may vary.' if rate else 'Check the live model price before submitting.')
    approve=st.checkbox('I approve one paid ArgoLink generation and the upload of selected image and voice references I have permission to use.')
    journal=project_dir/'jobs.jsonl'
    def log(row):
        with journal.open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
    if st.button('Submit one generation',type='primary',disabled=not(argo and approve and prompt.strip() and voice_valid)):
        try:
            with st.spinner('Uploading references and submitting one job…'):
                job=e.submit(argo,gm,prompt,sec,res,ratio,refs,mode,audio_refs)
            s.job=job;log({'task_id':job,'model':gm,'seconds':sec,'resolution':res,'estimated_usd':rate*sec if rate else None,'time':time.strftime('%Y-%m-%d %H:%M:%S')});st.success('Submitted. Task ID: '+job)
        except Exception as ex:error(ex);st.warning('Check ArgoLink Generation Tasks before trying again, in case the submission succeeded.')
    st.divider();st.markdown('**Track / retrieve generation**')
    if journal.exists():
        try:
            jobs=[json.loads(line) for line in journal.read_text(encoding='utf-8').splitlines() if line.strip()]
            st.dataframe(jobs,use_container_width=True,hide_index=True)
        except Exception:pass
    else:jobs=[]
    recent=[j['task_id'] for j in reversed(jobs)] if journal.exists() and 'jobs' in locals() else []
    selected=st.selectbox('Saved task ID', ['']+recent,index=recent.index(s.job)+1 if s.job in recent else 0)
    manual=st.text_input('Or paste a task ID from ArgoLink',key='manual_job_'+project)
    task=manual.strip() or selected or s.job
    if st.button('Check task status',disabled=not(argo and task)):
        try:
            data=e.status(argo,task);st.info(f"Status: {data.get('status','unknown')} · Progress: {data.get('progress','—')}")
            if data.get('status')=='done':st.success('Ready to download using the button below.')
        except Exception as ex:error(ex)
    if st.button('Download completed MP4 to project',disabled=not(argo and task)):
        try:
            if e.status(argo,task).get('status')!='done':raise ValueError('Task is not complete. Check status again later.')
            with st.spinner('Downloading video…'):
                p=e.download(argo,task,e.unique(folder,'generated_'+task,'.mp4'))
            st.success('Saved '+p.name);show(p)
        except Exception as ex:error(ex)
    st.caption('Task IDs are stored on the hosting disk so you can resume after restarting. Do not resubmit a pending generation.')

if section=='Extend video':
    st.subheader('Extend Video • Seedance 2.5')
    st.write('Native video-to-video continuation, not a last-frame restart. Extend either end of a clip, then review and join the new footage locally.')
    st.caption('ArgoLink returns only new footage. Continuity of movement, sound and appearance is AI-generated and not guaranteed. No extra OpenAI key is required.')
    ext_journal=project_dir/'extensions.jsonl'
    def ext_log(row):
        with ext_journal.open('a',encoding='utf-8') as f:f.write(json.dumps(row,ensure_ascii=False)+'\n')
    if not vids:st.info('Import a video in Media library first.')
    else:
        src=st.selectbox('Source clip',vids,format_func=lambda p:p.name,key='ext_src')
        try:
            d=e.info(src)['duration'];st.video(str(src));st.caption(f'Original duration: {d:.2f} seconds')
            direction=st.radio('Direction',['forward','backward'],format_func=lambda x:'Sequel — continue after the clip' if x=='forward' else 'Prequel — continue before the clip',key='ext_direction',horizontal=True)
            if d<2:st.warning('Choose a clip at least 2 seconds long.')
            else:
                maximum=min(d,30.)
                context=min(10.,maximum)
                if maximum>2:
                    context=st.number_input('Seconds of source to send (uses the end for sequel, beginning for prequel)',min_value=2.,max_value=float(maximum),value=float(min(10.,maximum)),step=.5,key='ext_context_'+project+'_'+src.name)
                if context<d-.01:st.caption('Economy context: only the selected ending (or beginning for prequel) is uploaded. All original footage is retained.')
                c1,c2=st.columns(2)
                seconds=c1.slider('New footage length (seconds)',4,30,30,key='ext_seconds')
                res=c2.selectbox('Extension resolution',list(e.EXT_RATES),key='ext_resolution')
                use_audio=st.checkbox('Generate audio',value=True,key='ext_sound')
                ext_imgs=st.multiselect('Optional character images',imgs,format_func=lambda p:p.name,max_selections=30,key='ext_imgs')
                ext_audio=st.multiselect('Optional character voice samples',sorted(voice_dir.glob('*.wav')),format_func=lambda p:p.name,max_selections=10,key='ext_audio')
                ext_prompt=st.text_area('Describe what happens next (or before)',height=150,key='ext_prompt',placeholder='Continue the same uninterrupted shot, preserving camera motion, lighting, character appearance, voice and ambience. Describe the next action…')
                st.caption('Sent prompt starts with “Extend '+direction+': ” followed by your exact text.')
                billed,estimate=e.extension_estimate(context,seconds,res)
                st.metric('Estimated extension charge (USD)',f'${estimate:.2f}')
                st.caption(f'Estimated {billed} billed seconds including input and provider minimum; actual charge may vary. [Current rates](https://argolink.io/en/models/seedance-2.5).')
                confirmed=st.checkbox('Approve one paid extension and upload the selected video context and references I have permission to use.',key='ext_confirm')
                if st.button('Generate extension',type='primary',disabled=not(confirmed and argo and ext_prompt.strip()),key='ext_go'):
                    try:
                        with st.spinner('Uploading video context and submitting extension…'):
                            job=e.submit_extension(argo,src,ext_prompt,seconds,res,direction,context,ext_imgs,ext_audio,use_audio)
                        ext_log({'task_id':job,'source':src.name,'direction':direction,'context_seconds':context,'new_seconds':seconds,'resolution':res,'estimated_usd':estimate,'time':time.strftime('%Y-%m-%d %H:%M:%S')})
                        s['ext_recent_'+project]=job;st.success('Submitted. Task ID: '+job)
                    except Exception as ex:error(ex);st.warning('Check ArgoLink Tasks before resubmitting to avoid duplicate charges.')
        except Exception as ex:error(ex)
    st.divider();st.subheader('Retrieve and assemble your extension')
    records={}
    if ext_journal.exists():
        for line in ext_journal.read_text(encoding='utf-8').splitlines():
            try:
                row=json.loads(line);records.setdefault(row['task_id'],{}).update(row)
            except (ValueError,KeyError,TypeError):continue
    ids=list(reversed(records));recent=s.get('ext_recent_'+project,'')
    selected=st.selectbox('Saved extension task',['']+ids,index=ids.index(recent)+1 if recent in ids else 0,key='ext_select_'+project)
    manual=st.text_input('Or paste a completed ArgoLink extension task ID',key='ext_manual_'+project)
    task=manual.strip() or selected
    record=records.get(task,{})
    if task:
        if st.button('Check extension status',disabled=not argo,key='ext_status'):
            try:
                data=e.status(argo,task);st.info(f"Status: {data.get('status','unknown')} · Progress: {data.get('progress','—')}")
            except Exception as ex:error(ex)
        if st.button('Download new footage',disabled=not argo,key='ext_download'):
            try:
                if e.status(argo,task).get('status')!='done':raise ValueError('Extension is not finished. Check status again later.')
                with st.spinner('Downloading extension…'):
                    p=e.download(argo,task,e.unique(folder,'extension_'+task,'.mp4'))
                ext_log({'task_id':task,'extension':p.name});record['extension']=p.name
                st.success('Saved '+p.name);st.video(str(p))
            except Exception as ex:error(ex)
    local_vids=[p for p in assets() if p.suffix.lower() in e.VIDEO]
    if len(local_vids)>=2:
        st.markdown('**Join original + extension (no AI API charge)**')
        def default_idx(name, fallback):return next((i for i,p in enumerate(local_vids) if p.name==name),fallback)
        c1,c2=st.columns(2)
        orig=c1.selectbox('Original clip',local_vids,index=default_idx(record.get('source'),0),format_func=lambda p:p.name,key='ext_orig_'+project+'_'+task)
        newclip=c2.selectbox('New footage only',local_vids,index=default_idx(record.get('extension'),1),format_func=lambda p:p.name,key='ext_new_'+project+'_'+task+'_'+str(record.get('extension','')))
        order=st.radio('Join order',['forward','backward'],index=1 if record.get('direction')=='backward' else 0,format_func=lambda x:'Original → extension' if x=='forward' else 'Extension → original',key='ext_order_'+task)
        st.caption('Original-quality mode copies encoded streams without recompressing. Compatible streams required. Original files are never altered.')
        reencode=st.checkbox('Allow high-quality re-encoding instead (CRF 16; matches original dimensions and frame rate)',key='ext_reencode_'+task)
        if reencode:st.caption('This converts both clips; some quality loss is possible. Separate ArgoLink downloads stay untouched.')
        if st.button('Save combined continuous shot',disabled=orig==newclip,key='ext_join'):
            try:
                with st.spinner('Assembling the shot locally…'):
                    out=e.combine_extension(orig,newclip,e.unique(folder,orig.stem+'_extended','.mp4'),order,allow_reencode=reencode)
                st.success('Saved '+out.name);st.video(str(out))
            except Exception as ex:error(ex)

if section=='Storage & deletion':
    st.subheader('Manage storage')
    st.warning('Download and verify backups before deleting. Deletion is permanent in the studio; it does not cancel paid ArgoLink jobs or delete provider copies. Close other studio tabs and finish active edits first.')
    choices=assets()+sorted(p for p in voice_dir.glob('*.wav') if p.is_file() and not p.is_symlink())
    choices=[p for p in choices if not p.is_symlink()]
    if choices:
        picked=st.multiselect('Select one or more files to delete',choices,format_func=lambda p:f'{p.parent.name}/{p.name} · {p.stat().st_size/10**6:.2f} MB',key='delete_media_'+project)
        size=sum(p.stat().st_size for p in picked)
        st.metric('Selected for deletion',f'{size/10**6:.2f} MB')
        confirm=st.checkbox('I have backed up any files I need. Permanently delete the selected files.',key='confirm_delete_'+project)
        if st.button('Delete selected files',disabled=not(picked and confirm),key='delete_go_'+project):
            try:
                for directory in (folder,voice_dir):
                    e.delete_media(directory,[p for p in picked if p.parent==directory])
                deleted=set(map(str,picked))
                for k in ('refs','result','plan_assets'):
                    s[k]=[p for p in s[k] if str(p) not in deleted]
                s.plan=None
                s.transcripts={p:t for p,t in s.transcripts.items() if p not in deleted}
                s['storage_notice']=f'Deleted {len(picked)} files ({size/10**6:.2f} MB).'
                st.rerun()
            except Exception as ex:error(ex)
    else:st.info('No media or saved voices in this project.')
    st.divider()
    st.subheader('Delete entire project')
    st.caption('Removes all media, saved voices and local task/analysis logs in this project. Provider task IDs may be lost from the studio. Other projects are not affected.')
    typed=st.text_input(f'Type the project name exactly: {project}',key='project_delete_text_'+project)
    agree=st.checkbox('I understand that the entire project will be permanently deleted.',key='project_delete_confirm_'+project)
    if st.button('Permanently delete this project',disabled=not(agree and typed==project),key='delete_project_'+project):
        try:
            e.delete_project(ROOT,project_dir)
            s['reset_deleted_project']=True
            st.rerun()
        except Exception as ex:error(ex)
