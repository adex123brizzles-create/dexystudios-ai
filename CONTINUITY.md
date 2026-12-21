# Next-clip continuity intelligence

The Director prepares references **before** submitting a new numbered video job.
No change to the existing one-pass and durable submission/recovery gates is
required; the continuity code does not retry or regenerate a prior take.

- Native continuation: retain the accepted previous video (same scene/time),
  original scene-specific project references and named locked voices. Add the
  previous video's last usable still when model capacity permits.
- Fresh continuation: after two consecutive native extensions by default, or for
  a deliberately fresh same-scene shot, use the same masters and the previous
  clip's ending still, without supplying that clip as a native extension.
- New scene/time: no immediately preceding ending still. Existing explicit
  requests to cite earlier footage, or returns to a known prior scene, can still
  use an approved earlier visual reference under the existing budget rules.

The ending image is extracted locally with FFmpeg at native dimensions as PNG,
  with a fallback to an earlier nonblank shot. It is cached by source filename,
  size and modification time. A missing, black, invalid, stale or capacity-limited
  reference does not trigger a new video generation. The original source is
  never edited. These generated stills are continuity anchors, not facial masters.

The autonomous Director proposes scene-specific project image filenames alongside
its speaker map, dialogue, new-reference proposals, and continuation intent.
Only approved project files are eligible; named known character masters are
included when relevant. Existing voice extraction and speaker verification
are reused; no other actor's voice is substituted. AutoFilm already uses
cast-specific references and voice locks. Ordinary AI Director proposals
can automatically attach the preceding still for Seedance reference-mode
continuations. Manual mode retains its explicit controls.

The integrated Seedance API accepts multiple reference images, video references,
and WAV samples in **reference** mode; the separate exact-first-frame mode
cannot accept other references. Therefore the ending still is passed as a
reference, not a guarantee of pixel-exact frame-to-frame continuity. The
two-extension default is a conservative engineering choice, not a provider-
validated quality threshold. AutoFilm also uses existing visual review findings;
Director sequence planning is not a new paid audiovisual review for every clip.
A frame-quality heuristic only rejects blank/dark transition frames; it is not
a semantic face-quality or motion-blur detector.

Tests use local synthetic footage or mocked submits. A real paid provider
generation is intentionally not required to test the scheduling logic.
