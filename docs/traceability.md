# Traceability: requirement → acceptance criterion → milestone → evidence

One table that answers two questions: "which tests prove this requirement?" and "is everything in the specification covered?". It is kept deliberately small: one row per acceptance criterion.

- Requirements (`FR-`) and acceptance criteria (`AC-`) are defined in `N2Watch_Production_Spec_v0.5.md`. Their IDs are never renumbered or reused.
- **Evidence** is the test's path and name, or for a manual check the work item holding the dated note. An empty cell means "not yet proven". Tests name the criterion they prove; once CI can list criteria without a test, this column is generated and no longer kept by hand.
- A criterion counts as met only when its evidence exists and passes on the main branch.

Milestones (section 14 of the spec): **M1** Foundation · **M2** Monitoring · **M3** AI pipeline · **M4** Library and search · **M5** Notifications · **M6** Release readiness.

## Acceptance criteria

| AC | What it proves (short) | Requirements | Milestone | Evidence |
|---|---|---|---|---|
| AC-01 | Same channel via different URL forms → one channel, two subscriptions | FR-02, FR-03 | M2 | `backend/tests/integration/test_subscriptions.py`: `test_ac01_two_users_following_one_channel_by_different_links_share_one_channel`, `test_ac01_a_bare_id_and_a_channel_url_resolve_without_youtube`; concurrency in `test_c4_two_users_adding_a_new_channel_at_the_same_moment_make_one_channel` (WI-009: handles through a fake resolver; the yt-dlp lookup is not run against YouTube) |
| AC-02 | First sync window is three local calendar dates ending at run start | FR-04 | M2 | `backend/tests/unit/discovery/test_windows.py`: `test_ac02_the_initial_window_is_three_local_dates_ending_at_run_start` (the specification's 20:46 SGT example) and the edge, time-zone and daylight-saving cases; `backend/tests/integration/discovery/test_initial_sync.py`: `test_ac02_the_first_sync_saves_only_videos_from_its_three_dates_up_to_run_start` (WI-015; the user's time zone is the operator's default until M4 slice 2; sources faked) |
| AC-03 | A later subscription gets its own initial sync | FR-04 | M2 | `backend/tests/integration/discovery/test_initial_sync.py`: `test_ac03_a_later_subscription_gets_its_own_initial_sync_and_reuses_the_videos`; `backend/tests/integration/test_subscriptions.py`: `test_wi015_c6_following_through_the_api_queues_each_users_own_initial_sync` (WI-015) |
| AC-04 | Manual sync of a historical date; not limited to RSS history | FR-06 | M2 | |
| AC-05 | Catch-up after missed scheduled checks, no duplicate AI work | FR-05, FR-08 | M2 | |
| AC-06 | Two simultaneous runs, one video → one record, one transcription job | FR-07, FR-08 | M2 | `backend/tests/integration/discovery/test_saving.py`: `test_ac06_two_simultaneous_runs_finding_the_same_videos_make_one_row_and_one_job_each`; no second `process_video` job while one is active or after success, in `test_c5_a_rediscovered_video_is_not_queued_again_even_after_its_job_finished` and `backend/tests/integration/jobs/test_stages.py` (WI-015) |
| AC-07 | Repeat sync of a completed video does no new download, ASR or summary | FR-08 | M3 | Summary part only: `backend/tests/integration/test_summaries.py`: `test_ac07_a_summarised_video_is_not_summarised_again` (WI-012: the stored summary is returned without calling the model; download, ASR and the repeat sync itself in M3 slice 7) |
| AC-08 | Summary fails after ASR → only the summary is retried | FR-08, FR-11 | M3 | Summary part only: `backend/tests/integration/test_summaries.py`: `test_ac08_a_failed_summary_stores_nothing_and_a_retry_writes_it` (WI-012: a failed summary stores nothing and a retry writes it from the given transcript; retrying only the summary job, with the transcript intact, in M3 slice 7) |
| AC-09 | English and Mandarin samples give readable, aligned transcripts | FR-09 | M3 | |
| AC-10 | Long audio: timestamps stay relative to the video; no boundary duplication | FR-09 | M3 | `backend/tests/unit/asr/test_transcribe.py`: `test_ac10_each_chunk_is_recognised_once_and_its_times_are_on_the_videos_timeline`, `test_ac10_a_time_past_the_end_of_its_chunk_is_kept_inside_the_chunk` (WI-014, fake models; on real long audio: M3 slice 7) |
| AC-11 | Readable transcript and segments hold the same text; one ASR run | FR-10 | M3 | `backend/tests/integration/test_transcripts.py`: `test_ac11_the_readable_transcript_is_the_segments_text_joined_with_no_word_changed` (English, Mandarin, mixed with symbols; the full text is derived from the stored segments, `store_transcript` has no recogniser) (WI-013: synthetic segments; on real audio in M3 slice 7) |
| AC-12 | `sing` and `SING` match every literal substring | FR-12 | M4 | |
| AC-13 | `新加坡` matches Chinese text | FR-12 | M4 | |
| AC-14 | Phrase split across two segments is found; link targets the first segment | FR-12, FR-13 | M4 | |
| AC-15 | `%`, `_` and punctuation are literal | FR-12 | M4 | |
| AC-16 | Match at 154,400 ms → link at 151 s | FR-14 | M4 | |
| AC-17 | Match at 2,000 ms → link at 0 s | FR-14 | M4 | |
| AC-18 | Another user's unsubscribed video: no results, no access, no counts | FR-01, FR-02, FR-13 | M4 (access rule built in M1) | Direct requests and lists (WI-018): `backend/tests/integration/test_library_access.py`: `test_ac18_a_video_of_a_channel_the_user_does_not_follow_is_answered_as_a_missing_one`, `test_ac18_a_malformed_video_id_is_answered_as_a_missing_one`, `test_ac18_lists_hold_only_videos_of_channels_the_user_follows`, `test_ac18_filtering_by_a_channel_the_user_does_not_follow_gives_an_empty_list`; `frontend/e2e/library.spec.ts`: `C7, AC-18: a video of a channel the person does not follow looks exactly like one that does not exist`. Search and its counts: M4 slice 5, with `video_is_visible_to` |
| AC-19 | Two users, one processed video → reuse; independent deliveries | FR-02, FR-16 | M5 | |
| AC-20 | Telegram succeeds, Slack fails → retry Slack only | FR-08, FR-16 | M5 | |
| AC-21 | Restart containers → accounts, subscriptions, jobs, transcripts, summaries persist | FR-07, §12 | M6 | |
| AC-22 | Destination or subscription disabled while a job is queued → no send | FR-16 | M5 | |
| AC-23 | Alignment unavailable → no fabricated timestamp; visible failure or marked degraded result | FR-09 | M3 | `backend/tests/unit/asr/test_transcribe.py`: `test_ac23_an_aligner_that_refuses_the_chunk_fails_the_transcription`, `test_ac23_speech_with_no_language_named_fails_rather_than_guessing_one`, `test_ac23_speech_the_aligner_returns_no_timings_for_fails_the_transcription`, `test_ac23_an_error_that_is_not_about_alignment_is_left_as_it_is`; `backend/tests/integration/asr/test_transcription_stage.py`: `test_ac23_an_alignment_failure_fails_the_job_at_once_and_saves_nothing` (WI-014: visible failure, ADR-0008; showing failed jobs to administrators is M6 slice 2) |
| AC-24 | Test message per destination; secrets never exposed | FR-15 | M5 | `backend/tests/integration/test_notification_destinations.py`: `test_ac24_c2_a_saved_destination_returns_a_hint_and_never_its_secret`, `test_ac24_a_test_message_that_arrives_is_reported_as_sent_without_the_secret`, `test_ac24_a_refused_test_message_is_reported_with_the_platforms_words_and_without_the_secret`, `test_ac24_an_unreachable_platform_is_reported_as_worth_trying_again`, `test_ac24_c2_nothing_about_the_secret_reaches_the_logs` (each for Telegram, Google Chat and Slack); `backend/tests/unit/notifications/test_sending.py`: `test_ac24_a_platform_quoting_the_secret_back_does_not_get_it_shown`, `test_ac24_sending_logs_no_address_and_no_secret` (WI-016: platforms faked at the edge with `httpx2.MockTransport`; no real platform was contacted) |
| AC-25 | Symbols inside or between words do not fail alignment; text unchanged | FR-09 | M3 | `backend/tests/unit/transcription/test_segments.py`: `test_ac25_symbols_inside_or_between_words_keep_the_text_exactly`, `test_ac25_symbols_between_tokens_are_kept_as_text`; `test_reconciliation.py`: `test_ac25_a_symbol_inside_a_token_splits_it_and_shares_its_time`, `test_ac25_time_shared_around_a_symbol_is_whole_milliseconds_inside_the_token` (WI-005: pure logic; real audio in M3 slice 7) |
| AC-26 | Chunks within the limit, cover the audio exactly, timestamps inside their chunk | FR-09 | M3 | `backend/tests/unit/transcription/test_chunking.py`: `test_ac26_chunks_are_no_longer_than_the_limit_and_cover_the_audio_exactly`, the other `test_ac26_…` cut tests, `test_ac26_a_timestamp_outside_its_chunk_is_kept_inside_it`, `test_ac26_every_timestamp_lies_inside_its_chunk_after_rounding` (WI-005: synthetic audio; the chunk loop in M3 slice 4) |
| AC-27 | Chunk boundary: English words not glued; no space between Han characters | FR-09, FR-12 | M3 | `backend/tests/unit/transcription/test_joining.py`: `test_ac27_english_words_either_side_of_a_boundary_are_not_glued`, `test_ac27_no_space_is_inserted_between_han_characters`, `test_ac27_a_boundary_between_mandarin_and_english_gets_a_space`; `test_chunk_transcripts.py`: `test_ac27_a_boundary_between_english_words_keeps_them_apart`, `test_ac27_a_boundary_between_han_characters_adds_no_space`, `test_ac27_an_english_full_stop_at_a_boundary_before_mandarin_ends_its_segment` (WI-007: hand-written text and tokens; real audio in M3 slice 7, OD-17) |
| AC-28 | English decimals and abbreviations: sentence-like segments, none over the maximum | FR-09 | M3 | `backend/tests/unit/transcription/test_segments.py`: `test_ac28_a_full_stop_the_text_leaves_ends_a_segment`, `test_ac28_a_full_stop_inside_a_word_or_before_a_comma_does_not_end_a_segment`, `test_ac28_an_abbreviation_before_a_space_ends_a_segment_early_as_accepted`, `test_ac28_mixed_chinese_and_english_segments`, the `test_ac28_…` maximum-length tests (comma nearest the middle, largest gap, ties, repeated cuts, exactly at the maximum, 30 s default) and `test_c1_a_long_segment_is_never_cut_inside_a_written_word` (WI-007: hand-written text and tokens; a single written word over the maximum is kept whole; real audio in M3 slice 7, OD-17) |
| AC-29 | Model stops at its token limit → transcript marked truncated | FR-09 | M3 | `backend/tests/unit/asr/test_transcribe.py`: `test_ac29_a_chunk_stopped_at_the_token_limit_marks_the_transcript_truncated`, `test_ac29_a_transcript_with_no_truncated_chunk_is_not_marked`; `backend/tests/unit/asr/test_transformers_models.py`: `test_ac29_a_chunk_is_truncated_when_it_used_its_budget_without_ending` (WI-014: the mark; stored in `videos.transcript_truncated` by WI-013; the administrators' view is M6 slice 2) |
| AC-30 | Tokens do not match the text → alignment error; nothing wrong is saved | FR-09 | M3 | `backend/tests/unit/transcription/test_reconciliation.py`: `test_ac30_tokens_that_do_not_match_the_text_raise_alignment_error`; `test_segments.py`: `test_c1_timings_out_of_order_raise_alignment_error` (WI-005: the error is raised); `backend/tests/integration/test_transcripts.py`: `test_c2_impossible_times_are_refused_before_anything_is_written` (WI-013: storage refuses impossible times and writes nothing; recording the error is M3 slice 4); `backend/tests/integration/asr/test_transcription_stage.py`: `test_ac23_an_alignment_failure_fails_the_job_at_once_and_saves_nothing` (WI-014: the error is recorded in the job's `last_error`, nothing saved) |
| AC-31 | SIGTERM during transcription → job requeued without using an attempt | FR-07, FR-08 | M3 | `backend/tests/integration/jobs/test_worker_stop.py`: `test_ac31_sigterm_during_a_job_returns_it_to_the_queue_and_another_worker_completes_it` (a child process and a real SIGTERM); `test_job_lifecycle.py`: `test_wi014_ac31_a_released_job_is_queued_again_without_using_an_attempt`; `test_worker.py`: `test_wi014_ac31_a_stopping_worker_gives_its_job_back_without_using_an_attempt`; `backend/tests/integration/asr/test_transcription_stage.py`: `test_ac31_a_stopping_worker_stops_inference_and_gives_the_job_back`, `test_ac31_a_stopping_worker_stops_the_download_and_removes_its_folder`; `test_worker.py`: `test_wi014_ac31_a_stopping_worker_claims_no_new_job` (WI-014). The audio's removal: `downloaded_audio` removes the attempt's folder however its block ends (WI-011), checked after a stop mid-download; after SIGKILL the folder is left to WI-011's sweep of abandoned folders; with real SIGTERM in the stack: M3 slice 7 |
| AC-32 | Notification links to the video's N2Watch page when the instance address is configured, else YouTube only | FR-16 | M5 | |
| AC-33 | Key journeys complete at phone and desktop widths; no horizontal scroll at 320 px | §12 Interface | M6 (each journey from the milestone that builds it) | |

## Release-gate checks that have no AC number

Section 17.8 of the spec lists further gate tests "in addition to all prior ACs". They are tracked here so that they are not forgotten. If any of them should become a numbered criterion, add it to the spec with `/spec-change`; do not number them here.

| Gate check (section 17.8 unless noted) | Requirements | Milestone | Evidence |
|---|---|---|---|
| Registration disabled / enabled / pending until approved | FR-01, §17.2 | M1 | `backend/tests/integration/test_administration.py`: `test_registration_is_closed_by_default`, `test_an_open_registration_creates_an_account_that_waits_for_approval`, `test_registrations_beyond_the_limit_are_refused_for_a_while`, `test_a_request_for_an_account_cannot_choose_its_role_or_status`, `test_a_taken_name_or_email_is_answered_like_a_new_one_and_creates_nothing`; `frontend/e2e/admin.spec.ts`: `a request for an account waits, …` (WI-010) |
| Username and email unique without regard to case | FR-01 | M1 | `backend/tests/integration/test_accounts.py`: `test_a_username_or_email_differing_only_in_case_is_taken` (WI-006); `test_administration.py`: `test_a_taken_name_or_email_is_answered_like_a_new_one_and_creates_nothing`, `test_a_created_account_is_active_and_its_details_are_checked` (WI-010) |
| Suspension and password reset revoke sessions | FR-01, §17.2 | M1 | `backend/tests/integration/test_administration.py`: `test_suspension_ends_every_session_of_the_account`, `test_a_password_reset_ends_every_session_and_the_old_password`, `test_a_password_change_checked_before_a_reset_does_not_overwrite_it`, `test_a_created_account_must_change_its_password_before_anything_else` (WI-010) |
| Last active administrator cannot be removed; no default password | §17.2 | M1 | `backend/tests/integration/test_administration.py`: `test_the_last_active_administrator_cannot_be_suspended_or_demoted`, `test_with_another_active_administrator_one_can_be_demoted_or_suspended`, `test_two_administrators_suspending_each_other_at_once_leave_one_active`, `test_an_administrator_removed_while_acting_is_refused_under_the_lock` (WI-010); `test_accounts.py`: `test_a_second_administrator_is_refused` and the `create_admin` tests (WI-006: no default password) |
| CSRF protection on state-changing requests | §17.2 | M1 | The guard: `backend/tests/unit/test_cross_site.py`. Subscriptions: `backend/tests/integration/test_subscriptions.py::test_c8_a_change_sent_from_another_site_is_refused_and_changes_nothing` (WI-009); accounts: `backend/tests/integration/test_administration.py::test_the_new_state_changing_routes_refuse_a_request_from_another_site` (WI-010); notification destinations: `backend/tests/integration/test_notification_destinations.py::test_c8_a_change_sent_from_another_site_is_refused_and_changes_or_sends_nothing` (WI-016) |
| IDOR and role-escalation tests on every resource | FR-01, §17.2 | M1, then every milestone | Accounts: `backend/tests/integration/test_administration.py`: `test_a_regular_user_is_not_permitted_any_administrative_route`, `test_nobody_signed_in_is_asked_to_sign_in_on_every_administrative_route`, `test_a_regular_user_cannot_raise_their_own_role_or_status_through_their_own_routes`, `test_a_request_for_an_account_cannot_choose_its_role_or_status` (WI-010). Notification destinations: `backend/tests/integration/test_notification_destinations.py`, the `test_c1_…` tests (WI-016). Subscriptions: `backend/tests/integration/test_subscriptions.py`, the `test_c2_…` and `test_c3_…` tests, with the two-user fixture in `backend/tests/integration/conftest.py` (WI-009) |
| Webhook SSRF: only approved hosts, no redirects, no private addresses | FR-15, §17.7 | M5 | At input: `backend/tests/unit/notifications/test_destination_fields.py` (the `test_c3_…` tables of hostile webhook URLs, bot tokens and chat IDs) and `backend/tests/integration/test_notification_destinations.py::test_c3_a_hostile_webhook_url_is_refused_by_field_and_nothing_is_saved`. At send time: `backend/tests/unit/notifications/test_sending.py`, the `test_c4_…` tests (own host only, no redirect followed, no proxy from the environment) (WI-016) |
| Duplicate stream delivery is a no-op | FR-08, §17.3 | M2 | `backend/tests/integration/jobs/test_queue_gate.py`: `test_gate_one_job_published_three_times_to_two_workers_runs_once_and_all_are_acknowledged`, `test_gate_a_duplicate_arriving_while_the_job_runs_is_acknowledged_and_dropped`, `test_gate_a_worker_takes_from_the_stream_only_the_message_it_starts`; claim race in `test_job_lifecycle.py::test_c2_two_workers_claiming_one_job_at_once_get_one_lease` (WI-008, no-op job) |
| Worker crash before and after commit | FR-08, §17.3, §18.3 | M2 | `backend/tests/integration/jobs/test_queue_gate.py`: `test_gate_crash_before_commit_the_job_is_reclaimed_and_finished_on_the_next_attempt`, `test_gate_crash_after_commit_the_redelivered_message_is_a_no_op` (WI-008: a child-process worker killed with SIGKILL) |
| Broker loss and outbox replay | §17.3, §18.3 | M2 | `backend/tests/integration/jobs/test_queue_gate.py`: `test_gate_broker_loss_jobs_lost_with_redis_are_replayed_from_the_outbox`, `test_gate_while_redis_cannot_be_reached_the_outbox_keeps_the_event` (WI-008: `FLUSHALL` and `CLIENT KILL`, not a host failure) |
| Lease renewal for jobs longer than the reclaim interval | §17.3, §18.3 | M3 | Heartbeat only so far: `backend/tests/integration/jobs/test_worker.py::test_c4_the_heartbeat_extends_the_lease_while_the_work_runs` (WI-008). A real long job on the transcription worker is M3; `backend/tests/integration/asr/test_transcription_stage.py`: `test_gate_the_lease_is_extended_while_inference_blocks_a_thread` (WI-014: the lease is extended while a thread blocks in inference; jobs longer than the reclaim interval on real hardware: M3 slice 7) |
| Scheduler restart and overlapping due schedules | FR-05, §17.4 | M2 | |
| Database backup and restore rehearsal | §17.8, §18.5 | M6 | |
| Load test: 100 accounts, 5,000 subscriptions, synthetic fixtures | §17.8, §18.5 | M6 | |
| Benchmarks: discovery, ASR real-time factor, summary throughput, search p95, queue lag | §17.8, §17.9 | M6 | |

## Requirements with thin coverage

Found while building this table. They are observations for the owner, not changes to the spec.

| Requirement | Gap |
|---|---|
| FR-01 Accounts and access | No numbered AC for login, roles or account states; covered only by the section 17.8 gate list above |
| FR-05 Scheduled sync | AC-05 covers catch-up only; nothing numbered for "no overlapping duplicate runs" or timezone/DST boundaries |
| FR-11 Summaries | AC-08 covers retry only; nothing numbered for long-transcript chunking, summary reuse across users, or transcript text treated as untrusted input |
| FR-13 Results and navigation | Nothing numbered for grouping, ordering, pagination or safe highlighting of untrusted text |
| FR-15 Destinations | AC-24 covers the test message; SSRF restrictions are only in the gate list (proven for WI-016 there) |

## Requirement index

| FR | Title | Spec section |
|---|---|---|
| FR-01 | Accounts and access | 3 |
| FR-02 | Shared content, isolated user data | 3 |
| FR-03 | Channel management | 4 |
| FR-04 | Initial synchronisation | 4 |
| FR-05 | Scheduled synchronisation | 4 |
| FR-06 | Manual synchronisation | 4 |
| FR-07 | Pipeline | 5 |
| FR-08 | Idempotency and recovery | 5 |
| FR-09 | Local multilingual ASR | 6 |
| FR-10 | One canonical transcript, two representations | 6 |
| FR-11 | Summary generation and reuse | 7 |
| FR-12 | Required matching behaviour (search) | 8 |
| FR-13 | Results and navigation | 8 |
| FR-14 | Timestamp URL generation | 8 |
| FR-15 | Supported destinations | 9 |
| FR-16 | Delivery rules | 9 |
