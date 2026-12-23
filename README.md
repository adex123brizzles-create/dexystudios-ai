# DEXY STUDIOS AI · Web Edition 2.5

This package adapts the existing Desktop 2.2 studio for one owner using a phone, tablet or computer through an HTTPS browser. It is not yet a hosted website. It does not replace the public movie catalogue or the catalogue's admin system. Intended eventual address: `ai.dexystudio.com`, after domain registration and DNS setup.

## Deployment on Render (one-time, requires an account and payment approval)

1. Extract the archive. Create a private Git repository and upload **all** these files including `streamlit-config.toml` and `render.yaml`. Never upload keys, passwords, desktop project media or personal files to the repository.
2. In Render, choose New > Blueprint and select the repository, or create a Docker web service with the included Dockerfile. The Blueprint requests a Frankfurt single-instance 0.5 CPU / 512 MB plan, 5 GB persistent disk mounted at `/var/data`, and an HTTP health check. Review the current price before approving any paid service. A free ephemeral instance is not suitable for keeping movie projects. This is a low-cost trial configuration. Larger uploads, downloads and FFmpeg editing can exhaust 512 MB RAM; upgrade if necessary. Render disks can grow but cannot shrink in place. A single-instance deployment is necessary because project files and session handling are not designed for horizontal scaling.
3. Set `DEXY_STUDIO_PASSWORD` to a new unique password of 16–72 UTF-8 bytes, preferably a randomly generated password. Keep this in Render environment secrets, not code. Startup refuses to run without it. Login username is `studio`. Do not reuse your ArgoLink or OpenAI key as this password.
4. Optionally add `ARGOLINK_API_KEY` and `OPENAI_API_KEY` in Render's environment secrets to avoid entering them on each device. Otherwise enter them into the password fields in the sidebar. Use a new ArgoLink key; revoke the previously shared key. Provider keys are separate from ChatGPT Plus and are not written to the project files. Render administrators with access to the service can manage environment secrets; protect the hosting account with MFA.
5. Deploy and wait for the service to pass health checks. Open the Render-provided HTTPS URL on your computer and phone. Confirm that a private/incognito window without the password receives HTTP 401 on the homepage and media endpoints. Confirm login and upload/playback/download a short harmless test clip. Do not send sensitive media until the live access controls have been checked. The public TLS endpoint is provided by Render; never expose the upstream Streamlit port (8501) to the internet. This app uses Caddy HTTP Basic authentication at the reverse proxy; the browser may remember login until you close it, so do not use on shared devices. The unauthenticated `/_stcore/health` endpoint exposes only health status.
6. If/when you own `dexystudio.com`, add `ai.dexystudio.com` as a custom domain to the web service and set the DNS CNAME exactly as Render instructs. Verify HTTPS before signing in. The public main site remains a separate service.

Docs: https://render.com/docs/blueprint-spec · https://render.com/docs/disks · https://render.com/docs/custom-domains · https://render.com/pricing

## Phone workflow

Open the HTTPS address in Chrome or Samsung Internet, sign in, open the sidebar to select a project and set API keys (if not already configured), then choose the desired tool from the Studio workspace dropdown. Upload up to 100 MiB per file from your phone gallery or file manager. Use Media library to preview and download saved files. The browser uploads media to your private server; editing now runs on the hosted server rather than on the phone or PC. Expect longer processing for larger files; keep the tab open during actions. ArgoLink task IDs are saved so you can manually check results later from another device. Automatic background retrieval is not included. Do not submit a second job just because a phone connection drops; verify the task in the provider dashboard first.

## Default extension workflow

Choose Extend video, select a video, Sequel, default context 10 seconds (or the full source if shorter), default NEW footage 30 seconds. Set resolution, optional voice/image refs, and your prompt. Approve one generation after reviewing the indicative cost. Check status and download the returned continuation. Then choose the untouched original and new clip and Save combined continuous shot. Source context is a temporary tail; it does not truncate the source file. Example: 30s original, last 10s uploaded, 30s requested new footage, approximately 60s joined output. Local extension join defaults to verified compatible-stream copying with no re-encoding. If streams are incompatible, save separately or explicitly select high-quality re-encoding to match source dimensions and frame rate; no intentional cutting or dissolves, but timing can round to frames and AI continuity is not guaranteed. Prequel and adjustable reference duration remain available. Provider pricing and duration limits may change. No paid API testing has been performed.

## Storage and migration

Projects and JSONL logs live under `/var/data/projects` on the persistent disk. Keep existing Windows projects intact; import videos and images from them through the web UI. Existing voice WAVs can be transferred into their project `Voices` directory via authenticated hosting shell access, or re-extracted. There is no automatic desktop-to-cloud migration or sync. Back up files frequently; storage and traffic may incur fees. Monitor disk usage in the sidebar and hosting console. Use the same single account on phone and laptop but avoid simultaneous edits/submissions to a project.

## Privacy and limitations

This is a private single-owner studio, not a public multi-tenant SaaS or a shared team system. It does not expose a customer registration, subscription, or payment system. Uploads and model logs reside on the server. Selected frames/dialogue may be sent to OpenAI, selected reference media and prompts to ArgoLink only on approval. Use media and voice samples you own or have permission to reuse. Video analysis samples frames, and transcription is optional. No scriptwriting is included. No additional AI charge for frame extraction, audio extraction, trim or combine, but hosting resources and transfer costs apply. Keep all API and hosting credentials out of chats and source code.

This source package was syntax-checked and the continuation reference handling and assembly were tested with local synthetic media and mocked provider submission. Full browser UI, Docker/Caddy configuration at runtime, phone access, live deployment and paid APIs still need testing. It is not ready to expose to the internet until the above live security checks pass.

## Original quality
Generated MP4s and imported files are stored byte-for-byte, and downloads deliver those same files. No forced output bitrate or resolution applies to unedited media. Extension joins default to stream copy (requires ffprobe, installed by Docker); conservative codec compatibility checks may reject some otherwise playable clips. Explicit fallback re-encodes at CRF 16 / AAC 256 kbps, with some possible loss. General edits also re-encode; crop and join sizes derive from source pixels rather than a fixed 720p canvas. Extracted stills are PNG; analysis previews and reference uploads may still be resized or compressed for API use. Provider output quality and browser playback are separate. High-quality exports may increase file size, processing time and hosting charges.

## Storage management (2.5)
Select Storage & deletion in the workspace dropdown. Select one or multiple media/voice files, review their sizes, confirm and delete. The entire project can also be deleted with typed-name confirmation. Download and verify backups first; stop other editing sessions. This removes server copies, not provider copies or paid tasks. Disk capacity charges do not fall when files are deleted. The sidebar displays project storage and filesystem free space. Existing quality-preserving generation/download behavior is unchanged.

For an existing, not-yet-deployed 2.4 GitHub repository, replace app.py, engine.py, render.yaml and README.md at the repository root. Keep the other five files. The expected base trial price is $8.25/month (compute $7 and 5 GB disk $1.25), excluding tax and extra usage. Verify in Render before deployment.

### AutoFilm / AutoAds (5.5.0)

Open a project, type a complete movie or ad brief into Director, or choose **AutoFilm / AutoAds** above the composer. Choose **Seedance 2.5** or **Seedance 2.6** under Video engine. Set the duration, aspect ratio, resolution and estimated USD media budget. Check the engine and estimate before approval. The durable server worker can keep running after the browser is closed.

AutoFilm plans the story, independently critiques screenplay batches, resolves named character catalogue entries, imports copies of originals, generates GPT Image reference sheets, reviews those sheets, attaches scene-specific locked original references, and renders each clip. For native extension, the selected Seedance engine receives the preceding video context. Each new take is checked for geometry/duration, visual identity and continuity; connected Gemini provides optional native audio review. A failed gate gets bounded retries within the estimated media cap and then stops before further scenes rather than using a defective identity. Ambiguous submissions are not duplicated on restart. Known task IDs resume polling. Original takes and generated sheets are retained.

The final output tries lossless stream copy first, with optional explicitly authorized high-quality normalization if incompatible. AutoPublisher can stage the actual finished movie and thumbnail as a ready-to-review draft; no external upload or public publication occurs automatically. The image/video cap uses the studio's provider-rate snapshot, not an actual provider billing limit; bounded text/vision/audio model charges are separate. Identity and acting review are AI estimates, not guarantees. Seedance 2.5 and 2.6 both support native extension. Existing jobs keep their selected engine.

#### Seedance 2.6 on ArgoLink

Choose **Seedance 2.6** in Video studio, Extend video or AutoFilm, or ask Director to use it. Select 720p, 1080p or 4k and 4–30 seconds. A native extension keeps the source framing. For a fresh shot, choose 16:9 for landscape or 9:16 for portrait. Pair WAV voice references with an image or video. Review the estimate again after changing the engine or references. [ArgoLink pricing and reference limits](https://argolink.io/en/models/seedance-2.6) were checked on 23 December 2026.

Run `python -m unittest test_seedance26` for offline checks with simulated uploads and submissions.

The existing numbered production workflow remains available independently. Run the new offline tests with `python -m unittest test_autofilm test_production test_autopublisher`.


#### First-speaking voice lock (5.5.1)

For each character with no saved voice, AutoFilm plans a clean solo 2–3 second spoken line in their first speaking clip. After visual/audio approval, native Gemini audiovisual analysis (or the configured ArgoLink audio-analysis fallback) must confidently map actual dialogue to that exact cast ID and a non-overlapping timestamp. The original source clip is used to extract a separate PCM WAV; silent or ambiguous samples are rejected. The journal stores source clip, task ID, timestamps, and locked filename. Later speaking scenes attach only the correct cast member's locked audio reference, with an explicit numbered mapping. Existing voices are never overwritten. Configured Gemini audio review compares later speech with the locked WAV. An unclear first-clip sample may trigger a bounded retake, while unavailable audio analysis pauses rather than submitting further paid video. Older in-progress jobs backfill from previously accepted speaking clips before starting the next render. AI review remains imperfect and requires a supported connected audio-analysis provider.
