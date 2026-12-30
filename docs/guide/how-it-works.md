---
icon: lucide/workflow
---

# How it works

```mermaid
flowchart TB
    A[Browse<br/>.mkv and .mp4 files] --> B[Queue<br/>one job at a time]
    B --> C[Prepare<br/>probe, crop, pick tracks]
    C --> D[Encode<br/>video and audio in parallel]
    D --> E[Join and check<br/>mkvmerge, duration]
    E -->|fails| F([Job failed<br/>nothing published]):::out
    E -->|passes| G([name_conv.mkv<br/>next to the source]):::out
    G --> H[(Original<br/>kept)]:::store
    H -->|you delete it| I([Removed]):::out
    classDef store fill:#2f9d9526,stroke:#2f9d95
    classDef out fill:#2f9d9566,stroke:#2f9d95
```

## The job, step by step

1. **Browse.** The file browser shows the `.mkv` and `.mp4` files of the mounted library.
2. **Queue.** You select files and settings. Jobs run one after another, and progress is pushed to the browser over WebSocket.
3. **Prepare.** The video codec is detected and black bars are found by sampling eight points. Audio and subtitle tracks are picked as set on the Settings page.
4. **Encode.** SVT-AV1 encodes the video, scaled down if it exceeds the preset's size limit. Audio is normalized in two passes and encoded to Opus at the same time.
5. **Join and check.** `mkvmerge` joins both parts into a temporary file. Its duration may differ from the source by at most 2 seconds.
6. **Publish.** The result appears as `<name>_conv.mkv` next to the source, with the source file's mode and owner.

Video that is already AV1 is copied instead of re-encoded, without cropping or scaling. Audio is still converted. If the source duration is unknown, the duration check is skipped.

## Output safety

Existing outputs are never overwritten; delete the previous conversion before encoding again. Files with the same stem, such as `movie.mp4` and `movie.mkv`, share an output name and cannot be queued together.

Originals are never deleted automatically. Deleting one in the app requires a completed conversion record whose source and output sizes still match the files. Keep that history until you finish removing originals. Unrecorded outputs and files changed since conversion need manual review outside the app.

<figure markdown="span">
  ![History of finished jobs with source and output sizes](../assets/history-light.webp#only-light)
  ![History of finished jobs with source and output sizes](../assets/history-dark.webp#only-dark)
  <figcaption>History after converting generated test videos</figcaption>
</figure>
