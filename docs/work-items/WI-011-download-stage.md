# WI-011: A worker can turn a video ID into a temporary 16 kHz mono WAV, refusing what it must not download and never keeping the audio

- **Status:** In progress
- **Milestone:** M3 (slice 3)
- **Requirements:** FR-07 (temporary audio, job folder), FR-08 (bounded, classified retries), FR-06 and OD-09 (live and upcoming are skipped), FR-09 (English and Mandarin)
- **Spec sections:** §5, §15 (no stored audio), §17.3 (permanent and transient failures), §18.1, §18.4, §19.2, §19.8, §19.9 (clean-up, messages for users), §19.12 ("Download")
- **Depends on:** WI-001 · decisions OD-15 (Decided, ADR-0006, under delegation), OD-09 live part (Confirmed under delegation)

## Outcome

The worker of a later slice can call one function with a video ID and its job ID and get a 16 kHz mono WAV of the video's audio in a folder of that job's own, which is deleted when the call's block ends, whatever happened. Before anything is downloaded, live, upcoming, too long, private, members-only and other-language videos are refused with a reason that says whether retrying could help and what a user may be told.

## In scope

- `backend/src/n2watch/download/`, a new feature package:
  - **video IDs:** the 11-character check and the canonical watch URL, the only text that reaches yt-dlp (§19.2);
  - **checks before download** on the details YouTube gives: live, upcoming and `post_live`; availability; the language label (ADR-0006); duration over the maximum or missing (§19.8);
  - **failures:** one exception with a reason; each reason is permanent or retryable and has a message written for users or none (§17.3, §19.8, §19.9); yt-dlp's error text mapped to a reason;
  - **the yt-dlp adapter:** asks YouTube once for details, hands them to the checks, then downloads the same result, audio only (`bestaudio/best`), into the job folder; progress as fractions;
  - **conversion** with FFmpeg to 16 kHz mono 16-bit WAV, as an argument list with no shell, with a timeout;
  - **the stage:** a context manager that makes the job folder (named after the job ID), runs the above and removes the folder on the way out; and a sweep that removes folders a crashed worker left behind, older than a configured age (FR-07).
- Settings: where job folders go, the maximum duration, the network and conversion timeouts, the age of an abandoned folder.
- `yt-dlp[default,deno]` pinned (§18.1, §19.8).

## Out of scope

- Calling the stage from a queue job, attempts, backoff and `Retry-After`, recording the reason on the job, progress writes: the transcription worker (M3 slice 4) and the end-to-end slice (M3 slice 7), on the queue of WI-008. This item exposes a plain function so that they wire it.
- Decoding the WAV to float32 samples and chunking: M3 slice 4 (spec §19.3; WI-005).
- FFmpeg and the yt-dlp runtime in an image: there is no worker image on this branch, and a new image or service needs the owner. Follow-up.
- Shorts and discovery-time live filtering: M2 slice 3 (OD-09).
- Parsing links typed by users into IDs: the channels slice (WI-009) and later the video pages.

## Criteria and test plan

No numbered criterion in spec §13 covers the download stage alone (AC-07 and AC-31 need the worker). Local criteria; all unit tests in `backend/tests/unit/download/`, no network, yt-dlp faked at its edge.

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| C1 | Only a valid 11-character video ID reaches yt-dlp, as `https://www.youtube.com/watch?v=<id>`; anything else is refused before a folder is made or YouTube asked | unit | `test_video_ids.py`: valid IDs; hostile ones (path traversal, option-like `-…`, URLs, a trailing newline, non-ASCII digits, wrong length); `test_stage.py`: a hostile ID never reaches the fake source and makes no folder |
| C2 | Live, upcoming and `post_live` videos, videos over the maximum duration or of unknown duration, private, members-only and sign-in-only videos, and videos labelled neither English nor Chinese are refused before any download; finished recordings, unlabelled videos, English and Chinese labels are accepted | unit | `test_checks.py` for each case and the boundary (exactly the maximum); `test_youtube.py`: a refusal from the checks means yt-dlp is never asked to download |
| C3 | Every failure carries a reason that says whether a retry could help: YouTube's refusals of the video (private, age, members, unavailable) and every refusal of C2 are permanent; the bot check, other yt-dlp errors and conversion failures are retryable. Users get a written message only for permanent reasons, a generic one otherwise | unit | `test_failures.py`: each of yt-dlp's reasons from §19.8 with its `ERROR: [youtube] <id>:` prefix, unknown text, case; `test_youtube.py`: a `DownloadError` from details and from download |
| C4 | The audio handed on is a 16 kHz mono 16-bit WAV made by FFmpeg run with an argument list and no shell; an unreadable file, a missing FFmpeg and a timeout are retryable failures | unit (real FFmpeg, skipped when it is not installed) | `test_conversion.py`: a 44.1 kHz stereo WAV becomes 16 kHz mono; the command is a list, inputs prefixed `file:`; the three failures |
| C5 | The job folder is named after the job ID and removed when the block ends: after success, after a refusal, after a download or conversion failure, and after an exception in the caller's own code; a folder left by an earlier attempt of the same job is replaced; two jobs for the same video do not share or delete each other's folders; folders older than the configured age are swept, nothing else is | unit | `test_stage.py` with a fake source that writes a synthetic WAV; the sweep with an injected clock |
| C6 | Progress is reported as fractions from 0 to 1 | unit | `test_youtube.py`, from yt-dlp's hook dictionaries |

Failure cases to test: hostile input · crash in the middle · duplicate (same video, two jobs) · leftovers from a crashed attempt.

## Approach

Port Dongle's `pipeline/download.py` and `youtube.py` (ID check and URL only) with their tests, at commit `677bf600c384a80807bd0f58f6280b08ff56d186`. Deliberate differences:

- **Language:** Dongle refuses anything not Chinese; N2Watch refuses a label that is neither English nor Chinese, and never a missing label (ADR-0006).
- **Permanent and retryable:** Dongle fails every error alike. Here each reason is classified (§17.3): the bot check and unknown yt-dlp errors are retryable, so a network fault does not lose a video; the queue bounds the retries.
- **Availability** is checked on the details too (`private`, `premium_only`, `subscriber_only`, `needs_auth`), so a video yt-dlp describes without erroring is still refused before download.
- **Our own FFmpeg step.** Dongle used yt-dlp's `FFmpegExtractAudio` to a WAV at the source rate (over 1 GB for 2 hours, §19.3). Here yt-dlp only downloads, and one FFmpeg call writes 16 kHz mono 16-bit WAV (about 230 MB for 2 hours): the rate the model takes, with a timeout and our own error classification. The transcription worker's decode (§19.3) reads it unchanged.
- **One seam.** The stage talks to an `AudioSource` protocol with one method: fetch the details, let the caller's check approve them, download. The yt-dlp adapter is one implementation; tests give a fake that writes a synthetic WAV. YouTube is asked for details once, as in Dongle.
- **The folder holds only this job's files and is always removed** in `finally`; Dongle's `keep_audio` option is not carried over (§15). A sweep removes folders a killed worker could not.
- **Errors carry YouTube's reason** (trimmed) for logs and administrators, never as the user's message.
- **Units:** durations stay seconds here (an input check, not a stored time); nothing in this stage writes a timestamp.

**A disagreement to raise.** Spec §17.3 lists a separate download queue, while FR-07 and §19.9 delete the job folder when the job ends and §19.10 passes no audio between containers. If download were its own job, its audio would be deleted before transcription. This item takes the reading that works with both: the stage is a context manager, and the job that transcribes holds the audio only inside its block, so download and transcription run in one job. The worker slice (M3 slice 4) settles it; a separate download queue would need a decision on how audio is handed over.

## Steps

1. Work item, ADR-0006, OD-09 live part, the yt-dlp pin.
2. Video IDs, failures and checks (pure), with their tests.
3. Conversion with FFmpeg, with its tests.
4. The yt-dlp adapter with a fake YoutubeDL.
5. The stage and the sweep; settings.
6. Traceability note, `make check`, reviews, evidence.

## Progress

2026-12-08: started.

## Done checklist

- [ ] Every criterion has a passing test
- [ ] Format, lint, types and the full test suite pass, run after the last change
- [ ] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [ ] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [ ] No secret, credential or transcript text in logs, fixtures or commits
- [ ] Specification, ADRs, open decisions and code agree
- [ ] Independent review done; findings handled
- [ ] What was not verified is stated

## Evidence

All on 2026-12-08, on macOS (Apple Silicon), CPython 3.15.2, FFmpeg 9.1 (Homebrew, already installed; nothing was installed for this item).

- **Ported from** Dongle at commit `677bf600c384a80807bd0f58f6280b08ff56d186` (read only, through the `dongle-researcher` agent): `backend/src/dongle/pipeline/download.py` (options, the two yt-dlp calls, `check_supported`, `spoken_language`, `_reason`, the refusal wording, the progress hook) and the ID check and URL of `backend/src/dongle/youtube.py`; the job folder and `finally` clean-up of `worker/handlers/transcribe.py`. Tests from `tests/unit/pipeline/test_download.py` (the fake `YoutubeDL`, options, refusals, language, progress) and `tests/unit/worker/test_transcribe_handler.py` (own folder, deleted after success and failure). Not ported: link parsing (`VideoId.from_url`), the pre-queue `YouTubeVideoChecker`, `download_ranges`, `keep_audio`, metadata (title, channel). Every intended difference is under Approach.
- **Tests that fail without the behaviour** (each change undone after the run, `__pycache__` cleared): no `finally` clean-up → 10 tests fail; `post_live` allowed → 1 fails; FFmpeg's `-protocol_whitelist file` removed → 1 fails; a leftover folder reused instead of replaced → 1 fails.
- FFmpeg tests ran for real here (not skipped): `test_c4_any_audio_becomes_16_khz_mono_16_bit_wav`, the unreadable-file case and the five stage tests marked `needs_ffmpeg`.

## Follow-ups

- **Worker image (needs the owner):** the image that runs the download stage needs the Debian `ffmpeg` package; the yt-dlp runtime (yt-dlp-ejs and Deno) already comes through `uv.lock`. Spec §19.10 suggests one Dockerfile with two targets. The backend image is not changed here, so the API image now carries Deno through the lockfile without using it.
- **Wiring (M3 slice 4 or 7):** a worker calls `downloaded_audio` inside its job, in a thread (it blocks), passes the download settings in compose, maps `DownloadFailed.retryable` to retry or fail, records `reason` and `detail` on the job and shows `message_for_users`; calls `remove_abandoned_job_folders` at start-up. Settle the disagreement under Approach (one job for download and transcription, or a hand-over of audio between jobs).
- **Live and upcoming videos (OD-09, M2 slice 3):** they are refused permanently here; discovery must offer a finished recording again once it is available, or the job key must allow a new job for it.
- **One video ID check:** WI-009 (channels) parses links; when video pages arrive, link parsing and this ID check should live in one place.
- **ADR number:** ADR-0006 may collide with an ADR from a parallel branch; renumber at merge if so.
