# WI-015: Following a channel discovers its uploads of the last three local calendar dates, once, and queues each new video for processing

- **Status:** Done
- **Milestone:** M2 (slices 3 and 4)
- **Requirements:** FR-02, FR-04, FR-06 (discovery sources, Shorts and livestreams, date precision), FR-07, FR-08
- **Spec sections:** §4, §5, §10, §13, §17.3, §17.4, §19.8
- **Depends on:** WI-008 (queue), WI-009 (channels and subscriptions), WI-011 (video ID check, yt-dlp error wording), WI-013 (`videos` table) · decisions OD-09 (Confirmed here under delegation), OD-10 (ADR-0011, accepted under delegation)

## Outcome

When a user follows a channel, a discovery job finds the channel's uploads published from local midnight two days before up to the moment they followed it, in their time zone; each new eligible video gets one canonical row and one processing job, however many users and runs find it; and the Channels page shows the first sync as finished once discovery has succeeded for that subscription.

## In scope

- The rest of §10's `videos` columns beside WI-013's: `channel_id`, `title`, `youtube_url`, `published_at`, `publication_date`, `publication_precision`, `duration_seconds`; the upsert by `youtube_video_id` (one statement, constraint-backed).
- `subscriptions.last_successful_discovery_at` (§10, §17.4: the watermark per subscription) and the `sync_history` table (§10): one row per run, with who, which channel, trigger, window, status, counts and last error.
- A feature package `nt2w/discovery`: one seam `UploadSource` with two adapters, the RSS feed (recent uploads, exact times; parsed with the standard library) and yt-dlp (the channel's Videos and Live tabs, and Shorts when switched on, newest first, with each video's details); the eligibility rule (window, Shorts, upcoming and live); the date-window rules of FR-04 and ADR-0011.
- Initial synchronisation (FR-04) in `channels`: following a channel writes the run and its discovery job in the same transaction; the job discovers, saves the videos, queues processing and marks the subscription's first sync and watermark in one fenced transaction; a run for a removed or paused subscription is cancelled; resuming a paused subscription whose first sync never finished starts it again (the retry FR-04 asks for).
- Job stages `discovery` and `process_video` (payload: the job's `video_id`, a new `processing_jobs` column, §10). At most one `process_video` job per video while one is active or after one succeeded, by a partial unique index (FR-08); a video whose job failed is queued again when a run finds it. No `process_video` handler: WI-014 and M3 slice 7 supply it.
- The worker runs each job with the work of its stage, and leaves a job of a stage it has no work for queued; its entry point moves to `nt2w.worker_main`, which lists the stages' work.
- Settings: the default time zone for users (users have no time zone column until M4 slice 2), whether Shorts are included, the discovery timeout and the history walk's limit.

## Out of scope

- The scheduler, watermark catch-up and coalescing of channel windows: M2 slice 5. Manual date and range syncs, run status pages: M2 slice 6.
- A per-user time zone: M4 slice 2 (Settings page). Until then everyone has the operator's default.
- The `process_video` handler and stage chaining: WI-014, M3 slice 7.
- Showing a failed first sync on the Channels page: the run's status is recorded; showing runs is M2 slice 6.
- Running the adapters against YouTube (not allowed here).

## Criteria and test plan

| Criterion | Statement | Test level | What the test does |
|---|---|---|---|
| AC-02 | First sync starting 7 Dec 2026 20:46 SGT covers 5 Dec 00:00 SGT up to run start; older and future videos are excluded | unit + integration | `test_windows.py`: the window is 2026-12-04T16:00Z to 2026-12-07T12:46Z; edges inclusive/exclusive. `test_initial_sync.py`: a run with that window saves only the videos inside it |
| AC-03 | A subscription added later gets its own three-date initial sync | integration | `test_initial_sync.py`: a second user following the same channel later gets a run with its own window and its own completion |
| AC-06 | Two simultaneous runs discovering one video make one video row and one processing job | integration | `test_saving.py`: two transactions saving the same uploads at once; one row, one `process_video` job |
| C1 | RSS feed parsed safely: IDs checked, Shorts marked, exact times; a document type declaration (in any encoding), malformed XML or an oversized feed is refused; the body is asked for uncompressed | unit | `test_feed.py` |
| C2 | yt-dlp history: tabs walked newest first, stopping before the window; upcoming, live and not-yet-recorded streams skipped without a lookup; a missing tab is empty; a video YouTube refuses is skipped; a bot check or rate limit fails the walk; more uploads than the limit fails it for good | unit | `test_history.py` with yt-dlp's class replaced |
| C3 | Eligibility: Shorts excluded unless configured; upcoming and live excluded; date-only rule of ADR-0011 at both edges | unit | `test_windows.py`, `test_finding.py` |
| C4 | RSS first; yt-dlp only when the feed does not reach back to the window's start | unit | `test_finding.py` |
| C5 | A rediscovered video is not queued again while its job is active or after it succeeded, and is queued again after it failed; a date-only answer never replaces an exact time | integration | `test_saving.py`, `test_stages.py` |
| C6 | Following writes run and job in one transaction; the job marks only its own subscription; a second user's run does not change the first's state | integration | `test_initial_sync.py` |
| C7 | A crash after discovery but before saving saves nothing and the retry completes; a duplicate delivery after success is a no-op; a lost lease saves nothing | integration | `test_initial_sync.py` |
| C8 | Source failure: the run stays pending and the job retries; any failure of the last attempt fails the run with its error; more uploads than a source lists fails at once; the watermark does not move | integration | `test_initial_sync.py` |
| C9 | A paused or removed subscription's run is cancelled, unless it was resumed meanwhile; resuming a paused, unsynced subscription starts a new initial sync, once; saying "enabled" to an enabled one starts nothing | integration | `test_initial_sync.py` |
| C10 | The worker runs each stage's work and leaves a stage it cannot run queued and unclaimed | integration + unit | `test_stages.py`, `test_worker_main.py` |

Failure cases: duplicate (two runs, rediscovery, duplicate delivery) · crash (before and after the saving commit, lost lease) · wrong user (another user's run) · hostile input (XML with a DTD, IDs that are not IDs, oversized feed).

## Approach

Discovery is split where the network is: finding uploads asks YouTube with no transaction open; the job's work then returns a function that saves them, which the worker runs in the transaction that marks the job succeeded after checking the lease (WI-014's `SaveResult`), so a worker that lost its job writes nothing and a run's results never exist without its job's success. Only the failure of a last attempt is written by the work itself, under `hold_lease`. The saving upserts each video (the row lock serialises two runs finding the same video) and enqueues `process_video` with `ON CONFLICT DO NOTHING`; the unique index on `video_id` for that stage, over jobs that have not failed, makes "never twice" a constraint, not a check. The window is computed when the run is created and stored on it, so a retry covers the same window. The watermark is the window's end, never moved backwards.

The import layers change: `discovery` sits between the features that use it (`channels`) and the shared pieces it builds on (`download` for the video ID check and yt-dlp's error wording, `jobs`, `videos`), instead of an ignore per import.

## Steps

1. Work item, ADR-0011, registers.
2. Schema: videos columns, sync history, watermark, job video and stages; test helpers.
3. Jobs: `video_id` on enqueue, one `process_video` job per video, `hold_lease`, work per stage, `worker_main`. After merging WI-014, the discovery work returns a `SaveResult`.
4. Discovery: windows, feed, history, finding and saving, with tests.
5. Initial sync in channels, with tests; settings.
6. Done-check.

## Progress

- 2026-12-08: steps 1 to 5 done; merged `m1-integration` (WI-010, WI-014) and moved the discovery work onto WI-014's `SaveResult`. The run's job (`run_sync`) lives in `channels/sync_job.py` so that the API does not import the worker.
- 2026-12-08: done-check. Three reviewers (change, reliability, security); their findings and what was done with them are under Evidence.
- Decisions taken here: OD-09 confirmed and OD-10 decided (ADR-0011), both under delegation. The watermark `last_successful_discovery_at` is on `subscriptions`, not `channels` (§10, §17.4). `processing_jobs.video_id` has no foreign key, because the dispatcher loads only the jobs tables. The run table is `sync_history`, as §10 names it.
- Next: owner review.
- 2026-12-09: merged into `main` with pull request #1 (squash commit `0cf4607`), CI passing. Done.

## Evidence

`make check`, 2026-12-08, after the review fixes: exit 0. "All checks passed!" (Ruff); "Contracts: 1 kept, 0 broken." (import layers); "Success: no issues found in 150 source files" (mypy); "841 passed in 60.19s" (backend); "Test Files 11 passed (11)", "Tests 86 passed (86)" (frontend).

The backend image (`python:3.15.2-slim-trixie`, pinned) has system time-zone data: `ZoneInfo('Asia/Singapore')` loads in `nt2w-backend:local`.

Review findings and what was done:

- Reliability 1, change 1: a failed `process_video` job blocked the video for good, and the feed gives no live status, so a scheduled stream it lists is queued. Fixed: the unique index now covers jobs that have not failed (`uq_processing_jobs_process_video_not_failed`), and a rediscovered video whose job failed is queued again (tests in `test_saving.py` and `test_stages.py`). The live status gap in the feed is a follow-up for the processing stage.
- Reliability 2, change 2: a last attempt that failed other than with `SourceUnavailable` left the run pending. Fixed for any exception raised while finding uploads (`test_c8_any_failure_on_the_last_attempt_records_the_run_as_failed`). Not fixed: a worker killed on its last attempt, or a save that fails on it; see follow-ups.
- Reliability 3: resuming while a cancel was being saved lost the first sync. Fixed: the cancel re-reads the subscription under its row lock and, if resumed, raises so the job is retried (`test_c9_a_subscription_resumed_while_its_run_is_being_cancelled_keeps_the_run`).
- Reliability 4, change 3: a walk longer than its limit was retried. Fixed: `TooManyUploads` fails the run and the job at once with `PermanentJobError` (`test_c8_a_window_with_more_uploads_than_a_source_lists_fails_at_once`).
- Reliability 5: queued `process_video` jobs are re-published every redelivery interval until a worker runs that stage. Not fixed here; see follow-ups.
- Change 4, security note: the document type check was a byte search that a UTF-16 document passed. Fixed: the parser itself stops at a document type declaration (`test_c1_a_document_type_declaration_is_refused_in_any_encoding`). Security note: the size cap counted decompressed bytes. Fixed: the feed is asked for with `Accept-Encoding: identity`.
- Change 5: two sets of "not yet processable" streams. Fixed: one `NOT_YET_PROCESSABLE` in `sources.py`, used by both.
- Change 6: the watermark's docstring overstated. Fixed.
- Change 7: test file names in the plan. Fixed.
- Security 1 (low): following and resuming queue YouTube work without a per-user bound. Partly fixed: only a change from paused to enabled starts a first sync again (`test_c9_saying_enabled_again_queues_nothing_but_pausing_and_resuming_retries_a_failed_sync`). Rate limits and quotas are a §16 decision; see follow-ups.
- Security confirmed that the standard-library XML parser is safe here without defusedxml: expat is 2.7.4, checked in this session.

## Follow-ups

- M3 slice 7: the `process_video` stage must treat "not yet available" (upcoming, live, `post_live`) as worth retrying later, never as a final failure. The RSS feed gives no live status, so discovery queues a scheduled stream it lists.
- Until a worker runs `process_video`, the dispatcher re-publishes each queued job every `job_redelivery_seconds`, and the Redis stream is never trimmed. Resolve with M3 slice 7, or give the stream an approximate `maxlen`.
- M2 slice 6: a run whose job failed without the run being marked (worker killed, or its save failing, on the last attempt) stays `pending`. Show a pending run whose job has failed as failed (one join), or mark it in the dispatcher's reclaim pass.
- §16 rate limits and quotas: following made-up bare channel IDs, or unfollowing and following again, queues failing discovery work without a per-user bound.
- M4 slice 2: everyone's windows use the operator's `NT2W_DEFAULT_TIMEZONE` until users have a time zone.
- Not verified against YouTube: the feed's Shorts links. yt-dlp's missing-tab wording and its field shapes were checked on 2026-12-09 and can be checked again by hand (`backend/tests/live/youtube_history_walk.py`); that day's fix to the walk's memory, the limit on walks at once and the feed's retries are in ADR-0005's amendment.
- A walk looks up every video from the newest back to the window's start, between 1.5 and 2 s each, so a check of an old date on a busy channel is slow and reaches `NT2W_DISCOVERY_HISTORY_MAX_VIDEOS`. Reading only the videos near the window, by the approximate dates the tab's list can carry (never stored: ADR-0011), needs its own work item.
- A walk has no deadline of its own, only a time limit on each request. Two slow walks hold both of a worker's turns (`NT2W_DISCOVERY_HISTORY_CONCURRENT_WALKS`), and the discovery jobs waiting behind them can fill the stage's ten places, so that checks the feed would answer wait too. Nothing is lost and leases hold. A deadline checked between lookups, as the download stage has, belongs with the work item above (reliability review, 2026-12-09).
- A video YouTube shows without a publication date now fails the walk (ADR-0005's amendment). If one ever stayed undated for good, every check that walks past it would fail until the code changed; none is known.
- The Channels page does not show a failed first sync (M2 slice 6).
