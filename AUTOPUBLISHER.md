# Dexy AutoPublisher — owner-only beta
Open **AutoPublisher** from the Studio Home page (or /autopublisher). It is protected by the same Caddy password as the Studio. Existing project media, Director state, and archived assets are never edited by the publishing job.

## Server setup
Add these variables as **secrets in Render**, not in this public repository, browser storage, or a chat message. Restart the service only after configuration. The Studio Library workflow works without social credentials.

Facebook:
- DEXY_FB_PAGE_ID — numeric ID of your own Page.
- DEXY_FB_GRAPH_VERSION — a supported Graph API version for your Meta app, e.g. v27.0 if supported.
- DEXY_FB_PAGE_TOKEN — Page access token issued to an administrator of that Page. Use Meta's official developer tools and appropriate review/permissions (typically pages_show_list, pages_read_engagement, and any relevant Page/video read permission). The app requests published_posts and video_reels, not the current /videos write-only edge. Availability of Reel metadata, download source, and owner field varies by API version and Page permission. If the API withholds the source or ownership, use the original Studio Library file; no scraping or third-party downloading is used.

YouTube:
- Enable YouTube Data API v3 in a Google Cloud project, configure OAuth consent, and create an OAuth client. Obtain an offline refresh token for the exact Dexy Studios channel using authorized OAuth with scope https://www.googleapis.com/auth/youtube.force-ssl (covers private upload, thumbnail and visibility update). Configure the consent screen and test users as needed; refresh tokens in testing mode may expire.
- DEXY_YT_CLIENT_ID, DEXY_YT_CLIENT_SECRET, DEXY_YT_REFRESH_TOKEN, DEXY_YT_CHANNEL_ID (UC… channel identifier). The server checks authorized channel identity before upload and publishing and checks uploaded video ownership again before public visibility.
- There is no API password collection on the Studio page. Authorize once through official Meta and Google OAuth flows. Some unverified API projects may be limited to private uploads; check YouTube's current compliance and audit requirements. Thumbnail eligibility, upload limits, and audience/disclosure settings also apply.

## Workflow
1. Search for the movie title. Match episode-labelled original files by title/project; Facebook results are matched by captions. Number unlabelled candidates manually. The default chooses a unique Library original over a Facebook copy. Review all candidates; ambiguous sources require manual selection.
2. Enter the complete episode count. Confirm exactly one source per consecutive number, in order. Missing or duplicate episode numbers block assembly. Completeness depends on the count you enter and available source files.
3. AutoPublisher creates a movie in a separate persistent directory beside DEXY_DATA_DIR. It tries H.264/AAC stream copy for compatible episodes and validates duration. Mixed formats are normalized with CRF 18, first episode canvas (max long edge 1920), black padding rather than cropping, and 30fps. Original footage is never modified. The thumbnail is generated from a real movie still and title overlay. Metadata includes episode chapters; optional Improve metadata with AI uses the existing ArgoLink text model and may incur text charges. You can edit all metadata before upload.
4. Review the movie, thumbnail, title, description, tags, made-for-kids and realistic synthetic content declarations. Confirm **private upload**. YouTube is instructed not to notify subscribers at upload.
5. Check the actual upload in YouTube Studio. Confirm **public publishing** separately. If processing is incomplete, try again later. An interrupted or uncertain upload is blocked from blind retry to avoid duplicate videos. If the thumbnail upload fails after the movie succeeded, review/set thumbnail manually.

## Capacity and limitations
The current Render manifest specifies one 0.5 CPU/512 MB instance and 5 GB persistent disk. Only one publishing job may run at a time; original clip copies, normalized intermediates and final movie require disk space. Temporary source copies are cleaned after assembly. Finished movies remain in the publishing directory; the owner may download them. For large catalogs or frequent mixed-format encoding, increase disk and move encoding to a dedicated background worker before heavy use. A server restart interrupts work; incomplete uploads remain marked uncertain rather than re-uploading. This beta does not identify repeated recaps/intros, auto-trim scenes, convert portrait to full landscape, or guarantee every Facebook post is discoverable. No live Meta or Google tokens were available for the integration test.

## Tests
Run python -m unittest -v test_autopublisher. Tests create real short clips, verify stream-copy and mixed-format assembly, source preservation, missing/duplicate episode rejection, Facebook Page filtering, private-first API calls using mocks, and separate approval. Existing Studio regression suite remains unchanged.
