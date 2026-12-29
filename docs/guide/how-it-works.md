---
icon: lucide/workflow
---

# How it works

1. **File browser** shows `.mkv` and `.mp4` files from the mounted volume
2. **Select files** and choose conversion settings
3. **Jobs are queued** and processed sequentially in the background
4. **FFmpeg pipeline per file:**
   - Detect video codec (skip re-encode if AV1)
   - Crop detection via 8-point consensus sampling
   - Configurable audio and subtitle stream selection
   - SVT-AV1 video (+ subtitle) encoding and two-pass loudnorm audio
     normalization run as concurrent branches with live progress output
   - `mkvmerge` joins the two branches and finalizes metadata
5. **Real-time updates** are pushed to the browser via WebSocket
6. **Output** is saved alongside the source as Matroska (`_conv.mkv`), regardless of source container, with the source file's mode and owner

## Output safety

Outputs are published only after successful finalization and a duration check.
Existing outputs are never overwritten; delete the previous conversion before
encoding again. Files with the same stem, such as `movie.mp4` and `movie.mkv`,
share an output name and cannot be queued together.

Deleting an original requires a completed conversion record whose source and
output sizes still match the files. Keep that history until you finish removing
originals. Unrecorded outputs and files changed since conversion require manual
review outside the app.
