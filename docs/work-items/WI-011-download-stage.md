# WI-011: A worker can turn a video ID into a temporary 16 kHz mono WAV, refusing what it must not download and never keeping the audio

- **Status:** Done
- **Milestone:** M3 (slice 3)
- **Requirements:** FR-07 (temporary audio, job folder), FR-08 (bounded, classified retries), FR-06 and OD-09 (live and upcoming are skipped), FR-09 (English and Mandarin)
- **Spec sections:** §5, §15 (no stored audio), §17.3 (permanent and transient failures), §18.1, §18.4, §19.2, §19.8, §19.9 (clean-up, messages for users), §19.12 ("Download")
- **Depends on:** WI-001 · decisions OD-15 (Decided, ADR-0007, under delegation), OD-09 live part (Confirmed under delegation)

## Outcome

The worker of a later slice can call one function with a video ID and its job ID and get a 16 kHz mono WAV of the video's audio in a folder of that job's own (one per attempt), which is deleted when the call's block ends, whatever happened. Before anything is downloaded, live, upcoming, too long, private, members-only and other-language videos are refused with a reason that says whether retrying could help, whether the video may be available later, and what a user may be told.

## In scope

- `backend/src/nt2w/download/`, a new feature package:
  - **video IDs:** the 11-character check and the canonical watch URL, the only text that reaches yt-dlp (§19.2);
  - **checks before download** on the details YouTube gives: live, upcoming and `post_live`; availability; the language label (ADR-0007); duration over the maximum or missing (§19.8);
  - **failures:** one exception with a reason; each reason is permanent or retryable and has a message written for users or none (§17.3, §19.8, §19.9); yt-dlp's error text mapped to a reason;
  - **the yt-dlp adapter:** asks YouTube once for details, hands them to the checks, then downloads the same result, audio only (`bestaudio/best`), into the attempt's folder; progress as fractions; an overall deadline;
  - **conversion** with FFmpeg to 16 kHz mono 16-bit WAV, as an argument list with no shell, with a timeout;
  - **the stage:** a context manager that makes the attempt's folder inside the job folder (named after the job ID) in a download folder only this user can write to, runs the above and removes the folder on the way out; and a sweep that removes folders a crashed worker left behind, unchanged for a configured age (FR-07).
- Settings, in the workers' `JobSettings`: where job folders go, the maximum duration, the network, download and conversion timeouts, the age of an abandoned folder (checked against the maximum duration).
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
| C2 | Live, upcoming and `post_live` videos, videos over the maximum duration or of unknown duration, private, members-only and sign-in-only videos, and videos labelled neither English nor Chinese are refused before any download; finished recordings, unlabelled videos, English and Chinese labels are accepted. Live and upcoming are marked available later (not retried, no attempt spent), including an upcoming stream yt-dlp reports as an error | unit | `test_checks.py` for each case and the boundary (exactly the maximum); `test_youtube.py`: a refusal from the checks means yt-dlp is never asked to download; `test_failures.py`: yt-dlp's upcoming wordings, only live and upcoming available later |
| C3 | Every failure carries a reason that says whether a retry could help: YouTube's refusals of the video (private, age, members, unavailable) and every refusal of C2 are not retried; the bot check, a rate limit or captcha, other yt-dlp errors, a download past its deadline and conversion failures are retryable. Users get a written message only for reasons about the video, a generic one otherwise, and no message promises another attempt | unit | `test_failures.py`: each of yt-dlp's reasons from §19.8 with its `ERROR: [youtube] <id>:` prefix, the rate-limit and captcha wordings, unknown text, case; `test_youtube.py`: a `DownloadError` from details and from download; the deadline with an injected clock |
| C4 | The audio handed on is a 16 kHz mono 16-bit WAV made by FFmpeg run with an argument list and no shell; an unreadable file, a missing FFmpeg and a timeout are retryable failures | unit (real FFmpeg, skipped when it is not installed) | `test_conversion.py`: a 44.1 kHz stereo WAV becomes 16 kHz mono; the command is a list, inputs prefixed `file:`; the three failures |
| C5 | Each attempt works in its own folder inside a folder named after the job ID, removed when the block ends: after success, after a refusal, after a download or conversion failure, after an exception or a stop in the caller's own code; an earlier attempt's folder is neither used nor touched; two attempts of one job at once, and two jobs for one video, do not disturb each other; a download folder that is a symlink or that others can write to is refused; job folders unchanged for the configured age are swept, nothing else is, and a folder that vanishes meanwhile does not stop the sweep | unit | `test_stage.py` with a fake source that writes a synthetic WAV; the sweep with fixed times; `test_job_settings.py`: the abandoned age must be at least four times the maximum duration |
| C6 | Progress is reported as fractions from 0 to 1 | unit | `test_youtube.py`, from yt-dlp's hook dictionaries |

Failure cases to test: hostile input · crash or stop in the middle · duplicate (same video, two jobs; two attempts of one job) · leftovers from a crashed attempt · a download folder another user controls.

## Approach

Port Dongle's `pipeline/download.py` and `youtube.py` (ID check and URL only) with their tests, at commit `677bf600c384a80807bd0f58f6280b08ff56d186`. Deliberate differences:

- **Language:** Dongle refuses anything not Chinese; NT2W refuses a label that is neither English nor Chinese, and never a missing label (ADR-0007).
- **Permanent and retryable:** Dongle fails every error alike. Here each reason is classified (§17.3): the bot check and unknown yt-dlp errors are retryable, so a network fault does not lose a video; the queue bounds the retries.
- **Availability** is checked on the details too (`private`, `premium_only`, `subscriber_only`, `needs_auth`), so a video yt-dlp describes without erroring is still refused before download.
- **Our own FFmpeg step.** Dongle used yt-dlp's `FFmpegExtractAudio` to a WAV at the source rate (over 1 GB for 2 hours, §19.3). Here yt-dlp only downloads, and one FFmpeg call writes 16 kHz mono 16-bit WAV (about 230 MB for 2 hours): the rate the model takes, with a timeout and our own error classification. The transcription worker's decode (§19.3) reads it unchanged.
- **One seam.** The stage talks to an `AudioSource` protocol with one method: fetch the details, let the caller's check approve them, download. The yt-dlp adapter is one implementation; tests give a fake that writes a synthetic WAV. YouTube is asked for details once, as in Dongle.
- **A folder per attempt, always removed** in `finally`, inside the job's folder; Dongle's `keep_audio` option is not carried over (§15). An attempt whose lease expired may still be running, so a new attempt never deletes it. A sweep removes job folders a killed worker left, once nothing in them changed for the configured age. The download folder must be the worker user's own and writable by no one else.
- **An overall download deadline**, enforced in the progress hook, beside yt-dlp's socket timeout.
- **Errors carry YouTube's reason** (trimmed) for logs and administrators, never as the user's message.
- **Units:** durations stay seconds here (an input check, not a stored time); nothing in this stage writes a timestamp.

**A disagreement, raised as OD-35.** Spec §17.3 lists a separate download queue, while FR-07 and §19.9 delete the job folder when the job ends and §19.10 passes no audio between containers. If download were its own job, its audio would be deleted before transcription. This item takes the reading that works with both: the stage is a context manager, and the job that transcribes holds the audio only inside its block, so download and transcription run in one job. The cost: a transcription retry, or a stop, downloads again, and the download holds the transcribing worker's slot. The worker slice settles OD-35.

## Steps

1. Work item, ADR-0007, OD-09 live part, the yt-dlp pin.
2. Video IDs, failures and checks (pure), with their tests.
3. Conversion with FFmpeg, with its tests.
4. The yt-dlp adapter with a fake YoutubeDL.
5. The stage and the sweep; settings.
6. Traceability note, `make check`, reviews, evidence.

## Progress

2026-12-08: built, reviewed by three independent reviewers, findings handled, `make check` passing; ready for the owner's review. Next: the transcription worker or pipeline slice wires `downloaded_audio` into a job (see Follow-ups) and settles OD-35.

2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done. GitHub's ubuntu-24.04 runner has no FFmpeg, the doubt recorded under Evidence: CI now installs the runner's package, and the FFmpeg tests run there.

## Done checklist

- [x] Every criterion has a passing test
- [x] Format, lint, types and the full test suite pass, run after the last change
- [x] The change reads well to a newcomer (`.claude/rules/code-style.md`)
- [x] Dependencies added are pinned and recorded; nothing unlisted was added without asking
- [x] No secret, credential or transcript text in logs, fixtures or commits
- [x] Specification, ADRs, open decisions and code agree
- [x] Independent review done; findings handled
- [x] What was not verified is stated

## Evidence

All on 2026-12-08, on macOS (Apple Silicon), CPython 3.15.2, FFmpeg 9.1 (Homebrew, already installed; nothing was installed for this item).

- **Ported from** Dongle at commit `677bf600c384a80807bd0f58f6280b08ff56d186` (read only, through the `dongle-researcher` agent): `backend/src/dongle/pipeline/download.py` (options, the two yt-dlp calls, `check_supported`, `spoken_language`, `_reason`, the refusal wording, the progress hook) and the ID check and URL of `backend/src/dongle/youtube.py`; the job folder and `finally` clean-up of `worker/handlers/transcribe.py`. Tests from `tests/unit/pipeline/test_download.py` (the fake `YoutubeDL`, options, refusals, language, progress) and `tests/unit/worker/test_transcribe_handler.py` (own folder, deleted after success and failure). Not ported: link parsing (`VideoId.from_url`), the pre-queue `YouTubeVideoChecker`, `download_ranges`, `keep_audio`, metadata (title, channel). Every intended difference is under Approach.
- **`make check` after the last code change** (after merging m1-integration with WI-008), exit 0: Ruff "79 files already formatted", "All checks passed!"; import-linter "Contracts: 1 kept, 0 broken"; mypy strict "Success: no issues found in 79 source files"; pytest "427 passed" (131 of them in `tests/unit/download/`, none skipped); Vitest "Tests 50 passed (50)"; API types up to date. Last run, after merging m1-integration with WI-012 and WI-013 and after every edit on this branch, exit 0: Ruff "95 files already formatted", "All checks passed!"; "Contracts: 1 kept, 0 broken"; mypy "Success: no issues found in 95 source files"; pytest "530 passed"; Vitest "Tests 50 passed (50)".
- **Tests that fail without the behaviour** (each change undone after the run, `__pycache__` cleared). Before review: no `finally` clean-up → 10 tests fail; `post_live` allowed → 1; FFmpeg's `-protocol_whitelist file` removed → 1; a leftover folder reused → 1. After review: the rate-limit markers removed → 1; one folder per job instead of per attempt → 13; the private-folder check removed → 2; the download deadline removed → 1.
- FFmpeg tests ran for real here (not skipped): the two in `test_conversion.py` and the five in `test_stage.py` marked `needs_ffmpeg` (six cases). Without FFmpeg they are skipped on a developer machine and fail in CI (`CI` set), so CI cannot pass without proving C4 and C5.
- **The two yt-dlp calls** (`extract_info(download=False)`, then `process_ie_result(download=True)`) and the wordings for rate limits and upcoming streams were checked by reading yt-dlp 2026.12.6's installed source (`extractor/youtube/_video.py`, `extractor/common.py` `raise_no_formats`, `downloader/common.py` `_hook_progress`), not against YouTube.

### Independent review

Three reviewers in fresh contexts. Every finding was checked against the code or yt-dlp's source before acting.

- **change-reviewer** ("ready after small fixes"):
  - YouTube's rate limit ("Video unavailable. This content isn't available, try again later…") was classed as permanent `UNAVAILABLE`. Confirmed in yt-dlp's source. Fixed: "try again later", "rate-limited" and "captcha" are retryable and checked before "video unavailable"; tests added. (Also found by reliability-reviewer.)
  - An upcoming stream or premiere reaches us as a yt-dlp error ("This live event will begin in…", "Premieres in…"), never as details, so it was retried as `DOWNLOAD_FAILED`. Confirmed (`raise_no_formats`, no `wait_for_video`). Fixed: those wordings map to `UPCOMING`; tests added. (Also found by reliability-reviewer.)
  - The generic message promised a retry the bounded queue may not make. Fixed; a test checks no message says "again".
  - FFmpeg-marked tests could be skipped silently in CI. Fixed without touching CI: skipped only when `CI` is unset. Whether GitHub's ubuntu-24.04 image has FFmpeg is not verified; if not, CI fails until a CI step installs it (needs the owner).
  - Two departures from §19.8 and §19.9, and the download-queue disagreement, were only in this work item. Fixed: recorded in the specification (own commit) and as OD-35.
  - yt-dlp's `DownloadError` beside our `DownloadFailed`: imported as `YtDlpError`. `.env.example`: one line per setting.
- **security-reviewer** (one low finding): an existing download folder was trusted without checking its owner, so on a host with other local users a fixed folder under `/tmp` could let another user swap a job's audio. Fixed: the folder must be a real folder owned by the worker's user and writable by no one else, else `UnsafeDownloadFolder`; tests for a world-writable folder and a symlink. Another owner cannot be tested without root. Everything else it checked held: ID check, folder names, FFmpeg arguments, the Deno solver's sandbox in this yt-dlp version, untrusted text kept to `detail`.
- **reliability-reviewer**:
  - Two attempts of one job shared one folder: an attempt whose lease expired, or one still in Docker's stop grace period, could delete or overwrite the files of the attempt that took over, which fencing cannot catch. Fixed: each attempt works in its own folder inside the job's folder and removes only that; the job folder goes when it is empty. Tests: two attempts at once, an earlier attempt neither used nor touched.
  - Rate limit and upcoming (above). Live and upcoming were also failed for good while the message promised later processing. Fixed: they are marked `available_later` (not retried, no attempt spent) and the messages say "can be processed", not "is processed"; how the worker or discovery takes them up again is a follow-up (OD-09).
  - The sweep judged a running job by mtime, which stops changing during transcription. Fixed in part: the age must be at least four times the maximum duration (checked at start-up; transcription measured at about 0.6 minutes per audio minute on CPU, §19.10), the sweep looks at the attempt folders' times too, and a folder that vanishes meanwhile is skipped instead of stopping the sweep. Exact protection (touching the folder on each heartbeat, or asking PostgreSQL whether the job runs) needs the worker: follow-up.
  - No overall limit on a download: a throttled trickle could hold a worker indefinitely. Fixed: `NT2W_DOWNLOAD_TIMEOUT_MINUTES` (default 30), enforced in the progress hook; test with an injected clock. That a raise in the hook propagates out of `process_ie_result` was read in yt-dlp's source, not run.
  - `on_progress` must not raise unless it means to stop the download (§19.9): now in the protocol's docstring.
  - Not acted on: none of its findings was judged unreal.

## Follow-ups

- **Worker image (needs the owner):** the image that runs the download stage needs the Debian `ffmpeg` package; the yt-dlp runtime (yt-dlp-ejs and Deno) already comes through `uv.lock`. Spec §19.10 suggests one Dockerfile with two targets. The backend image is not changed here, so the API image now carries Deno through the lockfile without using it.
- **Wiring (M3 slice 4 or 7):** a worker calls `downloaded_audio` inside its job, in a thread (it blocks), builds `YtDlpAudioSource` from the download settings, passes those settings in compose (the `x-backend-environment` anchor), maps `DownloadFailed.retryable` to retry (with a long delay for `BLOCKED_AS_BOT`: a rate limit lasts up to an hour) and `available_later` to a reschedule that spends no attempt, records `reason` and `detail` on the job and shows `message_for_users`; catches errors in its `on_progress`; runs `remove_abandoned_job_folders` periodically; and ideally touches the attempt folder on each heartbeat so that the sweep can never take a running job. Settle OD-35.
- **Live and upcoming videos (OD-09, M2 slice 3):** they come back as `available_later`; the worker or discovery must offer a finished recording again once it is available.
- **One video ID check:** WI-009 (channels) parses links; when video pages arrive, link parsing and this ID check should live in one place.
- **ADR number:** first written as ADR-0006, renumbered ADR-0007 because WI-012 took 0006 on m1-integration.
