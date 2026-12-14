# NT2W — Product Scope and Functional Specification

**Version:** 0.5 (2026-12-07; revised the same day with transcription and alignment lessons from the Dongle project, section 19) | **Status:** Production-oriented v1 specification; owner-confirmed choices and recommended defaults distinguished

**Tagline:** Too much to watch. Too little time.

## 1. Product objective

NT2W is a self-hosted, multi-user YouTube monitoring application. Users subscribe to channels, receive automatic video summaries, search previously processed transcripts, and open original videos at relevant timestamps. The goal is to help users decide what deserves their attention, not to replace watching every video or automatically determine personal relevance.

The initial deployment targets a self-hosted production service for 10–100 users, each monitoring 20–50 YouTube channels (200–5,000 subscription relationships before deduplication). Future commercial deployment may support public registration, billing and quotas, but these are not first production release requirements.

## 2. Scope and technology decisions

| Area | Requirement or decision | Status |
|---|---|---|
| Application | NT2W / `nt2w`, YouTube only | Confirmed |
| Deployment | Multi-user self-hosted Docker Compose; future commercial deployment | Confirmed |
| Frontend | Next.js App Router, TypeScript, shadcn/ui, Tailwind CSS | Confirmed stack; App Router recommended |
| Backend | Python, FastAPI, latest compatible stable SQLAlchemy 2.1.x, Alembic, Pydantic | Confirmed |
| Database | PostgreSQL | Confirmed |
| Authentication | Local username/password, required email, admin/regular roles; registration disabled by default, optional with admin approval | Confirmed |
| Media | RSS + yt-dlp discovery, authorised audio retrieval, FFmpeg/FFprobe, Deno and yt-dlp-ejs | yt-dlp confirmed; RSS/FFmpeg recommended |
| ASR | Local Qwen3-ASR and Qwen3-ForcedAligner; English/Mandarin. Chunking, alignment and segment building follow the approach proven in Dongle (section 19) | Confirmed; ASR size TBD (0.6B by default, ADR-0008); hardware: the owner's Mac for now (ADR-0025) |
| Summary | Local Ollama via OpenAI-compatible API | Confirmed; specific model TBD |
| Queue | Taskiq + taskiq-redis RedisStreamBroker + Redis Open Source 8 | Redis owner-preferred; queue recommended pending reliability gate |
| Scheduling | A scheduler process whose tick runs under a PostgreSQL advisory lock; schedules are PostgreSQL rows; no APScheduler (ADR-0015) | Decided under delegation, confirmed by the owner on 2026-12-11 |
| Search | PostgreSQL literal case-insensitive substring/phrase matching, pg_trgm GIN indexes | Recommended implementation of confirmed search behaviour |
| Notifications | Telegram, Google Chat, Slack through native HTTPS adapters on httpx (ADR-0012) | Destinations confirmed; adapters decided under delegation, confirmed by the owner on 2026-12-11 |
| Tests | Pytest and frontend tests; Vitest/Testing Library/Playwright recommended | Confirmed testing requirement |
| Logs | Configurable structured application logs | Confirmed |
| Timezone | Asia/Singapore default (`NT2W_DEFAULT_TIMEZONE`), configurable per user on the Settings page (WI-021) | Built under delegation, to be confirmed |

Use latest compatible stable releases at implementation time; pin exact dependency and container versions, including model revisions. Do not use floating production image tags. Recommendations in this document are proposed design defaults, not claims of explicit owner approval or validated performance.

## 3. Users, permissions and shared processing

### FR-01 — Accounts and access

- Support multiple authenticated users within one deployment.
- Each user manages their own channels, schedules, timezone, notification destinations and preferences.
- Provide administrator and regular-user roles. Administrators manage accounts and system-wide settings; regular users cannot manage other accounts.
- Administrators can create accounts. Username and email are required and case-insensitively unique; username/password login only. Self-registration is disabled by default; when enabled via config, self-registered accounts remain pending until admin approval. Pending, rejected and suspended accounts cannot access application resources. Email delivery and verification are future features.
- Enforce authorisation in every backend operation, including search, video details, transcript retrieval, manual sync and notification settings. Do not rely on hiding records in the UI.
- Store salted Argon2id password hashes (recommend pwdlib); never store plaintext passwords. Keep messaging credentials secret, encrypted at rest where persisted, and redact them from logs and responses.

### FR-02 — Shared content, isolated user data

A YouTube channel and video are globally unique within a deployment. If Alice and Bob subscribe to the same channel, discover each video once where practical, transcribe once, and reuse the standard summary. Each user still has independent delivery records and subscriptions.

A user may see processed videos from their active subscriptions only (proposed first production release visibility rule). Existing shared content can be reused when another user subscribes; it must not leak other users' identities, schedules, destinations or preferences. Unsubscribing removes that user's access under this rule without deleting shared content used by others. Retention and deletion policy for unreferenced content remains TBD.

## 4. Channel monitoring and synchronisation

### FR-03 — Channel management

- Add, list, enable/disable and remove subscriptions.
- Accept YouTube channel URLs, handles and canonical channel IDs; resolve to canonical channel ID before deduplication.
- Prevent duplicate subscriptions for the same user/channel.
- Multiple users may subscribe to the same channel.
- Validate supported YouTube URLs; do not accept arbitrary download URLs.

### FR-04 — Initial synchronisation

On first successful activation of a subscription, discover videos published during **today up to the run start time, yesterday, and the day before yesterday** in the user's timezone. This is three calendar dates, not a rolling 72-hour interval. Apply the same rule when adding a new channel later. If multiple users request the same videos, reuse existing processing.

Example: run starts 2026-12-07 20:46 Asia/Singapore. Window starts 2026-12-05 00:00 SGT and ends at 2026-12-07 20:46 SGT. In UTC: 2026-12-04 16:00Z through 2026-12-07 12:46Z. Proposed boundary convention: start inclusive, end exclusive; freeze end at run start to avoid shifting results.

Persist initial sync completion only after discovery succeeds. Failed runs must be retryable. AI processing may continue independently after discovery completes.

### FR-05 — Scheduled synchronisation

- Users configure one or more check times or intervals; daily schedules use their local timezone.
- Proposed default: 08:00, 12:00 and 20:00 local time; configurable, not a hard requirement.
- Persist schedules across restarts and prevent overlapping duplicate runs.
- Use a persisted successful discovery watermark and overlapping lookback (proposed: three calendar days) to detect uploads missed during downtime. For long outages, backfill from the last successful check; do not advance watermark on failed discovery.
- Coalesce overlapping channel discovery where practical, while maintaining user-specific eligibility and notification timing. A user's run must not be marked complete solely because another user's unrelated run succeeded.
- Define a bounded retry/backoff policy for transient source failures.

### FR-06 — Manual synchronisation

User can trigger a check for today, yesterday, a specific calendar date, or an inclusive date range, for all their subscriptions or one selected subscription. Convert the selected local dates into UTC boundaries; historical ranges end at the next day's local midnight, and current-day ranges are capped at run start. Reject future dates or clearly report that no future uploads can be retrieved. Return a run ID and status without blocking the web request on ASR.

Historical discovery must not rely on RSS alone because feeds have limited history. Proposed approach: RSS for recent discovery and yt-dlp channel enumeration for historical backfill. Exact publication timestamps may be unavailable; do not invent midnight as an exact publication time. Flag date-only metadata and document how boundary ambiguity is handled: a date-only video counts as inside a sync window when that date, in any time zone, touches the window (ADR-0011, confirmed by the owner on 2026-12-11). Discovery completeness depends on what YouTube exposes.

Defaults, confirmed by the owner on 2026-12-11 (OD-09): exclude Shorts, skip upcoming/active livestreams, include completed livestreams once recordings become available; make Shorts configurable. Retrieve only content the deployment is authorised to download and process.

## 5. Processing pipeline and deduplication

### FR-07 — Pipeline

```mermaid
flowchart TD
    A[Initial / scheduled / manual sync] --> B[Discover channel videos]
    B --> C[Upsert canonical video ID]
    C --> D{Transcript complete?}
    D -- No --> E[Retrieve authorised audio with yt-dlp]
    E --> F[Preprocess audio and run local Qwen ASR]
    F --> G[Persist aligned segments and derived full transcript]
    G --> H{Required summary exists?}
    D -- Yes --> H
    H -- No --> I[Generate and persist summary]
    I --> J[Create eligible per-user delivery jobs]
    H -- Yes --> J
    J --> K[Send pending notifications only]
```

- Discovery creates or updates video metadata and enqueues durable processing work.
- Audio is temporary; remove it after successful transcription and clean up abandoned temporary files under a configurable retention policy. Do not persist video/audio as library content. Give each job its own working folder named after the job ID, not the video ID, and delete it when the job ends, whether it succeeded or failed (section 19.9).
- Use database uniqueness constraints and atomic job claiming (or equivalent) to prevent concurrent workers from independently transcribing the same video.
- Commit each completed stage before moving to the next. Persist error details, attempts and retry state. Recover interrupted jobs after restart.
- Long-running download, ASR and LLM work must run outside synchronous HTTP request handlers.

### FR-08 — Idempotency and recovery

| Existing state | Required action |
|---|---|
| No video record | Upsert metadata and enqueue transcription |
| Metadata only / incomplete transcript | Resume or retry transcription |
| Complete transcript, no required summary | Generate summary only |
| Complete transcript and required summary | Reuse both; create only missing eligible deliveries |
| One destination failed | Retry that destination only |
| Delivery already recorded successful | Do not intentionally resend |

Use a unique YouTube video ID globally. A partially saved transcript must not be marked complete. Use a unique job identity or equivalent concurrency control and recover stale claims. Retry attempts must be bounded and visible to operators. Explicit reprocessing is an optional administrative feature, not normal sync behaviour.

Notification delivery is best-effort at-least-once: a crash after a remote service accepts a message but before local success is committed can create a duplicate on retry. Do not promise exactly-once external delivery unless the provider supports it.

## 6. Transcription and timestamp alignment

### FR-09 — Local multilingual ASR

- Use local Qwen ASR (Qwen3-ASR is the proposed model family); evaluate the 0.6B and 1.7B variants against available hardware.
- Automatically recognise English and Mandarin based on source audio; preserve spoken languages, including mixed-language content where supported.
- Handle long videos through chunking or streaming inference. Preserve offsets against the original video timeline and avoid duplicate/missing words at chunk boundaries. Proven approach: non-overlapping chunks of at most 60 seconds, cut in pauses, each chunk's offset added to its timestamps (section 19.3).
- Obtain accurate word/segment timing through supported ASR timestamp output or forced alignment. Group into sentence-like/natural speech segments. Do not fabricate timings from text length. The forced aligner times only letters and digits, so the punctuated text and the timed tokens must be reconciled character by character (section 19.6). The only permitted interpolation is inside one aligned token that spans a symbol, bounded by that token's real start and end.
- Record when the model stopped at its token limit in any chunk (a truncated transcript) and show it to administrators; do not present such a transcript as complete without that mark.
- Persist segment start and end offsets as integer milliseconds. Start must be nonnegative; end must be greater than or equal to start; segment order must be stable.
- If timestamp alignment fails, the video's transcription fails at once, without retries, since a retry repeats recognition and fails the same way. The failure is recorded on the job, no text-only transcript is kept, and no playback link is generated (ADR-0008, decided under the owner's delegation and confirmed by the owner on 2026-12-11).

### FR-10 — One canonical transcript, two representations

Run speech recognition only once per video. Canonical data is the ordered timestamped segment sequence. Derive the full readable text from those same segments (join and format paragraphs without changing words); optionally cache the derived text in the database for reading and summary generation. Regenerate it atomically when segments are replaced. Never use a second ASR run or an LLM rewrite to create a supposedly verbatim transcript.

Illustrative canonical output:

```json
{
  "video_id": "EXAMPLE_ID",
  "language": "en",
  "segments": [
    {"index": 0, "start_ms": 154400, "end_ms": 159800, "text": "Singapore has invested heavily in AI."},
    {"index": 1, "start_ms": 159800, "end_ms": 165500, "text": "Many Singaporean companies are adopting AI."}
  ]
}
```

Derived readable transcript:

> Singapore has invested heavily in AI. Many Singaporean companies are adopting AI.

Models report seconds; convert once when saving, `start_ms = round(start_seconds * 1000)`. Each segment also keeps its timed tokens (`[{"text", "start_ms", "end_ms"}]`) so that segments can be regrouped, or word-level seeking added later, without another ASR run (section 19.6; OD-16, confirmed by the owner on 2026-12-11).

The video detail page offers Summary, Full transcript and Timestamped transcript tabs. Display timestamps in MM:SS or HH:MM:SS, allow users to copy readable text, and provide a playback link for each aligned segment. ASR output is machine-generated and may contain errors.

## 7. Summarisation

### FR-11 — Summary generation and reuse

- Generate a structured, faithful summary from the completed transcript using a configurable LLM backend. Prefer local inference for self-hosted privacy; external providers are optional and must be explicitly configured.
- Default summary language: source language. A summary is written in the transcript's language, the one heard over the most audio; there is no output-language setting, since videos in more than one language are rare (OD-13, confirmed by the owner on 2026-12-11).
- Suggested summary structure: brief overview, key takeaways, important facts/arguments, original video link. Avoid introducing unsupported claims; distinguish speaker claims from verified facts.
- Handle transcripts exceeding model context limits via chunked summarisation and final consolidation.
- Reuse a standard summary across users. If later supporting multiple languages, templates or models, identify variants by video ID, language and a stable configuration/version key. New variants must not trigger another transcription.
- Treat transcript text as untrusted content, not instructions to the summariser. Never include credentials in prompts.
- A completed transcript with no segments comes from audio in which no speech was heard, such as music or silence (section 19.6). It has nothing to summarise: the video is done, gets no summary and no notification, nothing is recorded as failed, and its pages say that no speech was found (decided under the owner's delegation, to be confirmed).

## 8. Literal keyword and phrase search

### FR-12 — Required matching behaviour

Search across authorised videos using **case-insensitive literal substring matching**. No embeddings, RAG, semantic similarity, stemming, automatic translation or AI-generated search answers.

| Query | Transcript text | Expected |
|---|---|---|
| sing | Singapore | Match |
| sing | Singaporean | Match |
| sing | SINGAPORE | Match |
| sing | singing | Match |
| sing | missing / using | Match (intentional substring behaviour) |
| Singapore | Singaporean | Match |
| AI Singapore | AI Singapore | Match |
| 新加坡 | 新加坡政府 | Match |
| Singapore | 新加坡 | No match |
| 100% | 100% | Literal match; percent is not a wildcard |

Trim surrounding query whitespace. Empty query must not trigger a full library scan. Preserve internal whitespace as literal unless a documented normalisation policy is adopted. Decided (OD-19, confirmed by the owner on 2026-12-11): normalise transcript/query Unicode consistently (NFC) and join adjacent English segments with a space; for Mandarin avoid inserting artificial spaces between consecutive Han characters when stitching segments. Simplified/Traditional equivalence is not required.

**Cross-segment phrases:** A literal phrase may straddle adjacent transcript segments; searching each segment independently is insufficient. Search must support such matches. Suggested implementation: maintain a canonical searchable joined transcript and a mapping from text offsets to segment IDs/start times, or use an equivalent adjacent-segment strategy that does not silently miss boundary matches. Define and test the same joining/normalisation rules for full text and mapping. Match links target the first segment intersecting the occurrence. Do not concatenate across different videos.

### FR-13 — Results and navigation

- Default search scope: transcripts of videos in the requesting user's authorised subscriptions.
- Additional searchable fields: titles and summaries, returning video-level results without invented timestamps (OD-20, confirmed by the owner on 2026-12-11).
- Group results by video, displaying title, channel, publication date, original link and number of matching occurrences or segments (label the counting unit consistently).
- Show highlighted matching snippets and timestamps; multiple occurrences within a segment may be displayed together, while occurrences across segments include sufficient context.
- Sort video groups newest publication first; sort occurrences chronologically. Use deterministic tie-breakers and server-side pagination.
- Filter by subscribed channel and publication date range. Display times in the user's timezone.
- For each transcript result, provide a clickable timestamp and a direct YouTube link that starts the user's lead-in before the matching segment begins, clamped to zero. The lead-in is chosen by each user, from 0 to 30 seconds, default 3 (WI-021, under the owner's delegation; to be confirmed).
- Highlight text safely in the UI; escape untrusted transcript text and never inject raw HTML.

### FR-14 — Timestamp URL generation

```python
# Illustrative implementation; validate video_id as a canonical YouTube ID.
def playback_url(video_id: str, start_ms: int, lead_in_seconds: int = 3) -> str:
    start_seconds = max(0, (start_ms - lead_in_seconds * 1000) // 1000)
    return f"https://www.youtube.com/watch?v={video_id}&t={start_seconds}s"
```

Example: matching segment starts at 154,400 ms (02:34.4); generated link ends with `&t=151s` (02:31). Segment starts at 2,000 ms; playback begins at zero. This provides context before the matching subtitle segment, not necessarily exactly three seconds before the individual keyword. Word-level seeking is not an first production release requirement.

### Search storage and performance (proposed)

PostgreSQL `ILIKE` with escaped literal patterns and parameterised queries is suitable for initial case-insensitive substring matching. Consider `pg_trgm` and GIN indexes on searchable text/segments for scale. Ordinary token-based full-text search alone does not meet the substring requirement. Very short queries (especially Mandarin) may not benefit from trigram indexes; benchmark representative datasets and cap result sizes. The implementation must include access filtering in the database query and avoid leaking match counts for unauthorised videos.

Illustrative single-segment query (not sufficient by itself for cross-segment search):

```sql
SELECT ts.video_id, ts.start_ms, ts.end_ms, ts.text
FROM transcript_segments ts
JOIN videos v ON v.id = ts.video_id
WHERE EXISTS (
    SELECT 1 FROM subscriptions s
    WHERE s.channel_id = v.channel_id
      AND s.user_id = :authenticated_user_id
      AND s.enabled = true
)
AND ts.text ILIKE :escaped_literal_pattern ESCAPE '!'
ORDER BY v.published_at DESC, v.id, ts.segment_index;
```

Bind `:escaped_literal_pattern` after escaping `!`, `%` and `_` (in that order), then surrounding with `%`. User identity comes from the authenticated session, never an arbitrary client-supplied user ID.

## 9. Notifications

### FR-15 — Supported destinations

| Platform | Integration | Required configuration |
|---|---|---|
| Telegram | Bot API outbound send | Bot token, chat ID |
| Google Chat | Incoming webhook | Webhook URL; Workspace policy must permit webhooks |
| Slack | Incoming webhook | Webhook URL; workspace app permission may be required |

Only outbound HTTPS is needed for these notifications. No public inbound webhook endpoint, tunnel or port forwarding is required. WeChat and WhatsApp are explicitly excluded.

Each user can configure and independently enable multiple destinations; send a test message on explicit request. Apprise was proposed as a unified library; native adapters were chosen instead (ADR-0012). Store destination secrets securely; restrict webhook URLs to approved provider hosts and avoid following redirects to arbitrary internal addresses.

### FR-16 — Delivery rules

- Send one notification per eligible video per enabled destination after the required summary succeeds.
- Notification includes channel, title, publication time, summary/key takeaways and original YouTube URL. When the instance's public address is configured, it also links to the video's page in NT2W; without one, it carries the YouTube link only (owner decision 2026-12-07; AC-32).
- Initial and manual historical syncs are proposed to send notifications for newly eligible videos that have not already been delivered. Provide an option to suppress historical notifications to avoid flooding users. **Decided 2026-12-08 under the owner's delegation and confirmed by the owner on 2026-12-11 (ADR-0018):** a video is historical for a user when it was published before their first sync window for its channel, and initial when inside it; initial ones are sent unless `NT2W_NOTIFY_INITIAL_SYNC` is off, historical ones only when `NT2W_NOTIFY_HISTORICAL` is on.
- If a previously processed shared video is newly eligible for another user, reuse it and create that user's delivery records without rerunning AI.
- Persist delivery status per user/video/destination, retries and last error. Retry failures independently. Re-check subscription and destination eligibility before sending queued messages.
- Respect provider message-size limits, rate limits and retry guidance. Keep messages concise or safely split if necessary; retain full summary in the application.
- Notification credentials and content transmitted to messaging services leave the local environment. Document this explicitly.

Sample message (fictional):

```text
NT2W | New video summary
Channel: AI Technology
Title: The Future of AI in Singapore
Published: 7 Dec 2026, 10:30 SGT

Overview: The speaker discusses investment in AI and local deployment.
Key takeaways:
- Investment in AI research is increasing.
- Businesses are exploring local inference.

Watch: https://www.youtube.com/watch?v=EXAMPLE_ID
```

## 10. Conceptual data model

This schema is a developer starting point, not final migration DDL. PostgreSQL is the confirmed database; use version-controlled Alembic migrations. Store real publication timestamps and operational timestamps in UTC using timezone-aware types. Track date-only precision separately where necessary.

| Entity | Principal fields | Constraints / notes |
|---|---|---|
| users | id UUID, username, email, display_name, password_hash, role, status, email_verified_at (nullable), timezone, preferences, created_at, updated_at, last_login_at | Case-insensitive unique username/email; private. `timezone` is a current IANA zone (one listed in the tz database's `zone.tab`, or UTC), null until the user chooses one (the operator's default applies); the preferences so far are one column, `lead_in_seconds` (0 to 30, default 3; WI-021) |
| sessions | id, user_id, token_hash, expires_at, revoked_at | Store hashed opaque token; revoke on suspension/password reset |
| outbox_events | job_id, available_at, published_at | One row per job, written with it; the job ID is the event key and the whole message. Re-armed (published_at cleared) for a retry, a reclaimed lease or a replay after broker loss (ADR-0005) |
| audit_events | id, actor_user_id, action, target_id, created_at, details | Redacted administrative/security events; `channel_purged` records an administrator's purge with the channel's YouTube ID, name and video count (WI-029) |
| channels | id, youtube_channel_id, name, created_at, last_followed_at | Unique canonical YouTube channel ID; shared. `last_followed_at` is set when a subscription is removed, so for a channel no subscription references it is when the last follower left (ADR-0019, WI-029) |
| subscriptions | id, user_id, channel_id, enabled, initial_sync_completed_at, last_successful_discovery_at | Unique user/channel pair |
| videos | id, channel_id, youtube_video_id, title, youtube_url, published_at, publication_date, publication_precision, duration_seconds, language, full_transcript, transcript_status, transcript_truncated, asr_model, aligner_model, created_at, updated_at | Unique YouTube video ID; shared; full text derived from canonical segments; model names and revisions recorded with the transcript they produced |
| transcript_segments | id, video_id, segment_index, start_ms, end_ms, text, tokens (JSONB) | Unique video/index; validate timing; shared; tokens are read with the segment, never queried on their own |
| summaries | id, video_id, language, configuration_key, summary_text, status, created_at | Unique video/language/configuration key |
| schedules | id, user_id, check_times, interval_minutes, enabled, is_default, next_run_at, updated_at | One per user, private; daily times of day in the user's time zone or one interval, never both; a row the scheduler wrote for a user who never saved one is marked default and follows the operator's default times (ADR-0015) |
| notification_destinations | id, user_id, platform, name, encrypted_credentials, credential_hint, enabled, created_at | User-owned destinations; credentials encrypted with a key held outside the database, the hint shows only their last characters (section 17.7) |
| notification_deliveries | id, user_id, video_id, destination_id, summary_id, job_id, kind, status, attempts, created_at, updated_at, sent_at, last_error | Unique user/video/destination: one message per video and destination, never resent on purpose (WI-022). `kind` is how the video stands to the user's first sync (new, initial, historical; ADR-0018); `status` is pending, sending (an attempt began and recorded no outcome), sent, failed or skipped (no longer allowed, or held back by the history policy), with the reason in `last_error`; removing a destination removes its deliveries |
| processing_jobs | id, job_key, video_id, stage, status, attempts, fencing_token, available_at, claimed_at, heartbeat_at, lease_expires_at, finished_at, postponed_since, last_error, last_error_class, created_at | One active job per key (partial unique index over queued, running and retry_wait); the fencing token increases with every claim (ADR-0005). video_id is added with the first stage that has a video. postponed_since is when the job first had to wait for a cause outside it, such as a live stream; how long it may wait counts from there (ADR-0013). `last_error_class` is the failure's exception class, written with `last_error`, so that administrators see the kind of failure without its message, which can quote outside text (WI-026) |
| sync_requests | id, user_id, trigger_type, created_at, from_date, to_date, subscription_id | One per initial sync, scheduled check of a user or manual request; private; the dates are a manual request's, in the user's time zone |
| sync_history | id, user_id, channel_id, request_id, job_id, window_start, window_end, window_shortened, status, started_at, completed_at, discovered_count, last_error | One run per channel of a request; runs of different users on one channel with the same window in one scheduler tick share a discovery job; `window_shortened` marks catch-up cut to the limit |
| heartbeats | service, beat_at | Operational. The scheduler writes its row in every tick it runs, so the Admin jobs page, the metrics and the alert check read it (WI-026) |
| alerts | id, condition, subject, message, raised_at, last_seen_at, notified_at, resolved_at | Operational. At most one open alert per condition and subject (partial unique index); the message holds no transcript text, email or secret (ADR-0021, WI-026) |
| backup_runs | id, started_at, finished_at, succeeded, file_name, size_bytes, failure | Operational. One row per backup, written by the backup service; a success has its file and size, a failure a short fixed reason. The alert check reads the latest (ADR-0023, WI-027) |

Relationships:

```mermaid
erDiagram
    USERS ||--o{ SUBSCRIPTIONS : owns
    CHANNELS ||--o{ SUBSCRIPTIONS : referenced_by
    CHANNELS ||--o{ VIDEOS : publishes
    VIDEOS ||--o{ TRANSCRIPT_SEGMENTS : contains
    VIDEOS ||--o{ SUMMARIES : has
    VIDEOS ||--o{ PROCESSING_JOBS : processed_by
    USERS ||--o{ SCHEDULES : configures
    USERS ||--o{ NOTIFICATION_DESTINATIONS : owns
    USERS ||--o{ NOTIFICATION_DELIVERIES : receives
    VIDEOS ||--o{ NOTIFICATION_DELIVERIES : concerns
    NOTIFICATION_DESTINATIONS ||--o{ NOTIFICATION_DELIVERIES : destination
```

Persistent content should remain limited to channel/video metadata, transcripts and summaries, plus operational/account data needed for the multi-user features. No permanent audio/video library or vector database.

## 11. Application and service design

### Logical components

```mermaid
flowchart LR
    U[Authenticated web UI / CLI] --> API[Application API]
    SCH[Scheduler] --> JOB[Durable job management]
    API --> JOB
    API --> DB[(PostgreSQL)]
    JOB --> MON[YouTube discovery / yt-dlp]
    MON --> DB
    JOB --> ASR[Local Qwen ASR / alignment]
    ASR --> DB
    JOB --> SUM[LLM summarisation]
    SUM --> DB
    JOB --> NOT[Notification dispatcher]
    NOT --> TG[Telegram]
    NOT --> GC[Google Chat]
    NOT --> SL[Slack]
    NOT --> DB
```

Logical components share a Python package where appropriate. Deploy Next.js web, FastAPI API, PostgreSQL, Redis, scheduler, outbox dispatcher, stage-specific Taskiq workers, Qwen ASR/alignment service and Ollama. See section 17 for production responsibilities. Only the web ingress should be exposed by default; use internal networking, persistent volumes, temporary media workspace, health checks and restart policies.

### Proposed web pages

| Page | Function |
|---|---|
| Login | Authenticate; logout |
| Feed | Recent summaries from authorised channels, original watch links |
| Channels | Add/remove/enable subscriptions; initial sync status |
| Videos | Browse historical processed videos |
| Video details | Summary, readable full transcript, timestamped transcript |
| Search | Search phrase, highlight matches, filter, jump to YouTube |
| Schedule | Configure check times and trigger manual sync |
| Notifications | Configure and test Telegram, Google Chat and Slack |
| Settings | Timezone, summary language preference if supported, playback lead-in |
| Admin | Manage accounts, review jobs, failures and system settings |
| Admin channels | For administrators: the channels no one follows, and purging one after one confirmation that names what is lost (ADR-0019, WI-029; its own page since UX-085) |
| Admin jobs | For administrators: per stage, jobs waiting, waiting to retry and running, and how long the oldest due job has waited; succeeded, failed and retried in the last 24 hours; the scheduler's last heartbeat; the latest failed jobs with their error class and their video's title, never their message; the open alerts, and a warning when the scheduler is not ticking (the checks run inside it) or when the administrator has no destination to receive alerts. Refreshed every 30 seconds (ADR-0021, WI-026, UX-082 to UX-087). A failed job's video title is shown even when the administrator does not follow its channel: an administrator-only exception to FR-02's visibility rule, for operations, with no transcript or summary |

### Proposed API surface (illustrative; final contracts TBD)

| Method and path | Purpose |
|---|---|
| POST /api/v1/auth/login | Authenticate |
| POST /api/v1/auth/logout | End session |
| GET /api/v1/me | Current user, with their time zone |
| GET, PUT /api/v1/preferences | The user's own settings (time zone, lead-in); PUT replaces them (WI-021) |
| GET, POST /api/v1/subscriptions | List/create subscriptions |
| PATCH, DELETE /api/v1/subscriptions/{id} | Enable, disable or remove own subscription |
| POST /api/v1/subscriptions/{id}/first-sync | Start own subscription's first sync again after it failed; otherwise change nothing (WI-039) |
| POST /api/v1/sync-requests | Start manual date/range/channel sync; return 202 and the request ID with its runs (WI-019) |
| GET /api/v1/sync-requests, GET /api/v1/sync-requests/{id} | The user's own checks with each run's progress and outcome |
| GET, PUT /api/v1/schedule | The user's one schedule; PUT replaces it (WI-019) |
| GET /api/v1/videos | Paginated authorised video feed |
| GET /api/v1/videos/{id} | Metadata and summary |
| GET /api/v1/videos/{id}/transcript | Full or timestamped representation |
| GET /api/v1/search?q=sing | Paginated matching videos and transcript hits |
| GET, POST /api/v1/notification-destinations | List/create destinations; redact secrets |
| PATCH, DELETE /api/v1/notification-destinations/{id} | Update/remove own destination |
| POST /api/v1/notification-destinations/{id}/test | Explicit test notification |
| GET /api/v1/admin/jobs | The Admin jobs page's overview; administrators only (WI-026) |
| GET /api/v1/admin/unreferenced-channels | Channels no subscription references, with their video count and last-followed time; administrators only (ADR-0019, WI-029) |
| DELETE /api/v1/admin/unreferenced-channels/{channel_id} | Purge one: its videos, transcripts, summaries, deliveries and jobs, in one transaction; `409 channel_followed` if a subscription references it; audited; administrators only (ADR-0019, WI-029) |
| GET /api/v1/metrics | Prometheus text format, outside the OpenAPI schema; read with an administrator's session or `Authorization: Bearer` and `NT2W_METRICS_TOKEN` (at least 32 characters; unset by default, so only a session reads it) (ADR-0021, WI-026) |

Manual sync request example:

```json
{"from_date":"2026-12-05","to_date":"2026-12-07","subscription_id":"0b4f…"}
```

Search response example (fictional):

```json
{
  "query":"sing",
  "videos":[{
    "video_id":"EXAMPLE_ID",
    "title":"AI in Southeast Asia",
    "channel_name":"AI Technology",
    "published_at":"2026-12-07T02:30:00Z",
    "youtube_url":"https://www.youtube.com/watch?v=EXAMPLE_ID",
    "matches":[{
      "segment_index":0,
      "start_ms":154400,
      "end_ms":159800,
      "text":"Singapore has invested heavily in AI.",
      "playback_url":"https://www.youtube.com/watch?v=EXAMPLE_ID&t=151s"
    }]
  }],
  "next_cursor":null
}
```

Pagination and error responses are defined by ADR-0002 (2026-12-07): cursor pagination, RFC 9457 problem-details errors, and in URLs random UUIDs for NT2W's own resources and YouTube's IDs for videos and channels. The integer IDs in the examples above are illustrative, and so is the `/v1` segment: paths are `/api/<resource>` without a version, because the API and its only client, the frontend, are always deployed together (WI-003). All object IDs must be checked against authenticated user permissions. Rate-limit expensive manual requests and place sensible configurable caps on concurrent work and historical backfills. As built (ADR-0020, refined by ADR-0024; WI-029): a user follows at most `NT2W_CHANNELS_PER_USER` channels, and one more is refused with `409 channel_limit_reached`, since waiting frees no place; a user follows or resumes at most `NT2W_FOLLOWS_PER_HOUR` channels in an hour (the owner's decision, 2026-12-10; 20 by default), counted from the first syncs they start, a first sync tried again after it failed included (WI-039), so that removing a channel does not give its follow back, and one more answers `429 too_many_follows` with `Retry-After`, after the quota has been checked; sign-in and registration past their per-client limit (section 17.2), and search past its per-account limit, answer `429 too_many_requests` with `Retry-After`. Each limit is a setting in `.env.example`.

## 12. Non-functional requirements

- **Reliability:** durable stage completion, retry/backoff, recovery of abandoned jobs, no unnecessary repeated AI work.
- **Security:** authenticated access, server-side authorisation, secret redaction, safe webhook validation, safe subprocess invocation without shell interpolation, dependency updates, protected database and model services. For network access beyond localhost, configure appropriate TLS and access controls. The one exception is a trusted local network (ADR-0029): a new install answers there over plain HTTP while the switch `NT2W_LAN_ACCESS` is true, which `make install` sets, so that it can be tried from a phone; behind a reverse proxy with HTTPS the switch is false.
- **Privacy:** local storage and ASR; clearly disclose external LLM use or outgoing notification content. Do not send transcript text to an external model unless configured to do so.
- **Operations:** structured logs with run/job/video IDs, useful failure status, health checks, documented database backup/restore and migration process.
- **Performance:** bounded concurrent GPU jobs, paginated search and feeds, configurable download/processing timeouts. Numeric performance targets TBD after workload and hardware profiling.
- **Maintainability:** code organised by feature, each feature behind a small surface; one seam for each thing this specification says can vary (speech backend, summary provider, notification platform, pipeline stage), so that a variant is added without changing its callers; every value an operator tunes is a typed, validated setting with a default, listed in `.env.example`; formatting, lint and strict type checks run on every change. The standard is readability: a newcomer understands a file in one read. No abstraction is added for a need that does not yet exist.
- **Interface:** one responsive web application in which every task can be completed at phone width and at desktop width (there is no separate mobile application, section 15); WCAG 2.2 level AA as the floor; an English interface presenting English and Chinese content, each marked with its language; every data view shows its loading, empty, processing, error and success states. What good means above this floor is kept in `docs/ux/design-brief.md`.
- **Content rights:** respect applicable YouTube terms and content permissions. Commercial use, automated downloads, transcript retention/sharing and third-party content rights require review before launch. Do not circumvent access restrictions.

## 13. Acceptance criteria

| ID | Test | Expected result |
|---|---|---|
| AC-01 | Two users subscribe to the same canonical channel using different URL forms | One channel record; two subscriptions |
| AC-02 | First sync starts 7 Dec 2026 at 20:46 SGT | Includes eligible videos from 5 Dec 00:00 through run-start boundary, excludes older/future videos |
| AC-03 | Add a new subscription after first installation | Its own three-calendar-day initial sync runs |
| AC-04 | Manual sync for a historical local date | Only eligible uploads for that date; discovery not limited to RSS history |
| AC-05 | Restart after missed scheduled checks | Catch-up discovers missed eligible uploads without duplicate AI work |
| AC-06 | Two simultaneous runs discover one video | One canonical record and one logical transcription job |
| AC-07 | Repeat sync of completed video | No new download, ASR or identical summary inference |
| AC-08 | Summary generation fails after ASR | Retry summary only; transcript remains intact |
| AC-09 | English and Mandarin sample videos | Original-language readable and aligned transcripts produced; manually assess accuracy |
| AC-10 | Long audio with chunk boundaries | Ordered timestamps remain relative to original video; no obvious boundary duplication |
| AC-11 | Readable transcript vs aligned segments | Same spoken text; no additional ASR call |
| AC-12 | Search `sing` and `SING` | Both match Singapore, Singaporean, singing and other literal substrings |
| AC-13 | Search `新加坡` | Matches Chinese text containing that literal phrase |
| AC-14 | Search phrase split across two adjacent segments | Result found, playback targets first matching segment |
| AC-15 | Search `%`, `_`, or punctuation | Treated literally, not wildcard or executable input |
| AC-16 | Match starts at 154,400 ms | Link starts at 151 seconds with default lead-in |
| AC-17 | Match starts at 2,000 ms | Link starts at zero |
| AC-18 | User searches or directly requests another user's unsubscribed video | No results or unauthorised object access, including counts |
| AC-19 | Two users subscribe to same processed video | Reuse transcript/summary; independent eligible deliveries |
| AC-20 | Telegram succeeds; Slack fails | Retry Slack only; no repeat Telegram or AI processing |
| AC-21 | Restart local containers | Accounts, subscriptions, jobs, transcripts and summaries persist |
| AC-22 | User disables destination/subscription while job queued | No new send to disabled destination/subscription |
| AC-23 | Timestamp alignment unavailable | No fabricated playback timestamp; visible failure or explicitly marked degraded result |
| AC-24 | User tests each notification destination | Success/failure is reported without exposing tokens/webhook secrets |
| AC-25 | Transcript contains symbols inside or between words (`COVID-19`, `35℃`, `1+1=2`, `3.5`) | Alignment succeeds; text is stored exactly as recognised; the video does not fail |
| AC-26 | Long audio is split for ASR | Chunks are no longer than the configured limit and cover the audio exactly, without gaps or overlaps; every shifted timestamp lies inside its chunk |
| AC-27 | A chunk boundary falls between two English words, and between two Mandarin characters | English words are not glued together; no space is inserted between Han characters |
| AC-28 | English transcript with decimals and abbreviations | The period in `3.5` does not end a segment; segments are sentence-like and none exceeds the configured maximum length |
| AC-29 | The model stops at its token limit in one chunk | Transcript is marked truncated and visible to administrators |
| AC-30 | Timed tokens do not match the recognised text | Alignment error is recorded; no segments with wrong timings are saved |
| AC-31 | Transcription worker receives SIGTERM during a job | Job returns to the queue without using up an attempt; temporary audio is removed; another worker completes it |
| AC-32 | A notification is sent with, and then without, the instance's public address configured | With it, the message links to the video's page in NT2W and to YouTube; without it, to YouTube only |
| AC-33 | The key journeys (sign in, read a summary, search and jump to the moment, follow a channel) are run at phone width and at desktop width | Each completes at both widths; no page scrolls horizontally at 320 px |

## 14. Suggested implementation milestones

1. **Foundation:** repository, container deployment, database/migrations, account authentication and access control.
2. **Monitoring:** channel management, canonical IDs, initial/scheduled/manual sync, durable jobs and deduplication.
3. **AI pipeline:** yt-dlp, audio preparation, local Qwen ASR and alignment, full transcript derivation, summary generation, retries. Start from Dongle's download, chunking, alignment and sentence modules and their tests (sections 19.12 and 19.13), then add the English and mixed-language rules of section 19.7.
4. **Library and search:** personal feed, video details, substring/phrase search including segment boundaries, timestamp links and authorisation tests.
5. **Notifications:** Telegram, Google Chat and Slack, per-user destinations and delivery records, retry and test functionality.
6. **Release readiness:** restart recovery, security tests, representative English/Mandarin and long-video tests, backup/restore instructions, setup documentation and end-to-end local deployment verification.

## 15. Explicitly out of scope

- WhatsApp and WeChat; sources other than YouTube.
- RAG, embeddings, vector search, AI chat, semantic or translated search.
- Permanent storage of downloaded audio/video.
- Automatic personalised relevance ranking (users decide whether to watch from summaries).
- Interactive messaging bot commands and daily consolidated digests (future enhancements).
- Commercial billing, subscription tiers, payment integration, paid usage quotas, team workspaces, mobile application and Kubernetes. Optional admin-approved registration is in scope.

## 16. Remaining decisions and release gates

- Hardware/OS, GPU count/VRAM, Qwen ASR model size and Ollama model, context size and quantisation: benchmark on actual deployment before committing to throughput. Until then the ASR model size is a setting, 0.6B by default (ADR-0008). **Confirmed by the owner 2026-12-11, after the benchmark (OD-03):** 0.6B stays the default. **Decided 2026-12-11 by the owner (ADR-0027, OD-12):** `qwen3:4b-instruct` (Q4_K_M) with a context of 8,192 tokens is the default summary model the setup guide gives. **Decided 2026-12-11 by the owner (ADR-0028):** the models NT2W was tested with are the code's defaults, so that a new installation sets no model: `qwen3:4b-instruct`, and the Qwen3-ASR-0.6B and forced-aligner commits the owner's Mac used. An empty `NT2W_SUMMARY_MODEL` switches summaries off; the 1.7B model, which has no tested commit, still needs its revision set. **Decided 2026-12-10 by the owner (ADR-0025):** the host is the owner's Apple M4 Max Mac for now, with the stack in Docker and transcription and the summary model running natively on its GPU; it is benchmarked in `docs/operations/benchmark.md` (WI-034). Choosing a server reopens the decision and the benchmark.
- ASR loading route (section 19.10): the `qwen-asr` package on Python 3.12 with its pinned transformers 4.57.6, as section 18 assumes, or Hugging Face transformers' native Qwen3-ASR support, which Dongle runs on Python 3.14 with transformers 5.26.0 and torch 2.15.0 and without the `qwen-asr` package. The second route would let the transcription worker share the backend's Python version and lockfile. **Decided 2026-12-07 (ADR-0001): transformers-native**, kept in the separate `asr-env/` environment of section 18.2; verify licences and GPU wheels for it.
- Decisions taken by the owner on 2026-12-07 are recorded in `docs/open-decisions.md`, which is the authority on what is decided, and in `docs/adr/`. They confirm, as proposed in this document: the visibility rule (FR-02), the newest Python and PostgreSQL that pass the compatibility gate (section 18), the frontend libraries of section 17.1 and the lint and type tools of section 17.8. They add: API conventions (ADR-0002, section 11), web request and response types generated from the API's OpenAPI schema, a by-feature package layout, and the interface requirements of section 12. Wording elsewhere in this document that still says "proposed" or "recommended" for these items is superseded.
- English and mixed-language segment building (section 19.7) and a CUDA build of the transcription image were not exercised in Dongle; validate both before release. **CUDA build decided 2026-12-11 (ADR-0026, closes OD-18):** PyTorch's CUDA 13.2 build in a second dependency group of `asr-env/`, chosen with `compose.nvidia.yaml`, which also gives the transcription worker and Ollama the host's NVIDIA GPU. Its build installs PyTorch 2.15.0+cu132 (WI-035). It first ran on a GPU, an RTX 3060, on 2026-12-13 (`docs/operations/benchmark.md`).
- Policy for videos YouTube labels as neither English nor Mandarin: skip before download, or attempt and let ASR decide (section 19.8). **Decided 2026-12-08 under the owner's delegation and confirmed by the owner on 2026-12-11 (ADR-0007): skip before download when the label is present and is neither English nor Chinese; a missing label never skips.**
- Confirm recommended Taskiq/Redis selections after compatibility and fault-injection tests (Apprise: not used, ADR-0012; APScheduler: not used, ADR-0015). Celery is a fallback if queue reliability requirements cannot be met.
- Confirm retention/deletion policy, default Shorts/livestream policy, historical notification policy, summary variants, rate limits, backfill ceilings, resource quotas and measurable SLOs. **Decided 2026-12-09 by the owner:** shared content is never deleted automatically; an administrator purges a channel no subscription references (ADR-0019). Quotas and per-client rate limits are typed settings with defaults; measurable SLOs are set from a benchmark on the deployment host (ADR-0020). **Refined 2026-12-10 under the owner's delegation, to be confirmed (ADR-0024):** the channel quota answers `409`, search is counted per account, and sign-in and registration are counted per client only behind a declared reverse proxy (section 17.2). Built in WI-029. **Decided 2026-12-10 by the owner:** a user follows or resumes at most 20 channels an hour, as a setting (section 11). **Set 2026-12-11 under the owner's delegation and confirmed by the owner the same day (WI-034):** SLOs for the owner's Mac (ADR-0025), each measured there with room to spare, are in `docs/operations/benchmark.md`: page and search latency at 10 people at once, no server error under the load test, dispatch of a burst of jobs, transcription speed, and the time from a video being found to its summary. No availability SLO. They are set again on any other host.
- Validate notification credentials and workspace policies, YouTube discovery and publication timestamp reliability, multilingual alignment accuracy, and actual content permissions.
- Determine commercial distribution licence and audit dependencies, container images and model weight licences before public release. **Decided by the owner, 2026-12-10 (ADR-0022): NT2W's own code is AGPL-3.0-only;** the dependency, image and model-weight review remains a release task. Review YouTube terms and copyright permissions before automated downloading, transcript retention/sharing or commercial deployment.

## 17. Production technical design

### 17.1 Architecture and deployment

```mermaid
flowchart TD
  U[Users] --> W[Next.js web / same-origin ingress]
  W --> A[FastAPI]
  A --> P[(PostgreSQL)]
  S[Scheduler tick under advisory lock] --> P
  P --> O[Outbox dispatcher / reconciler]
  O --> V[(Redis streams)]
  V --> D[Discovery workers]
  V --> DL[Download workers]
  V --> T[Transcription workers]
  V --> M[Summary workers]
  V --> N[Notification workers]
  T --> Q[Qwen ASR + Forced Aligner]
  M --> L[Ollama]
  N --> X[Telegram / Google Chat / Slack]
  D --> P
  DL --> P
  T --> P
  M --> P
  N --> P
```

- Next.js App Router with TypeScript, shadcn/ui and Tailwind. Recommended TanStack Query, React Hook Form, Zod and Lucide. FastAPI owns authorization and all database access; Next.js can act as BFF but must not duplicate domain logic or write directly to the database. Use same-origin routing for session cookies. Do not cache private user-specific data across sessions.
- FastAPI + SQLAlchemy 2.x + Pydantic + Alembic; recommend async SQLAlchemy with psycopg 3 async driver and one session per request/task. Use bounded connection pools; no shared AsyncSession across concurrent tasks. Run migration as one explicit deployment job before serving traffic, not independently in every replica.
- Use shared backend package/image for API, scheduler, dispatcher and worker commands. Separate ASR and Ollama images isolate model dependencies. Use Docker Compose GPU profile where supported (for NVIDIA: `compose.nvidia.yaml`, ADR-0026); Ollama may also be a separately managed local endpoint. Do not assume NVIDIA Docker GPU support on macOS; document host-native inference option where appropriate.
- Suggested containers: web, api, postgres, redis, migrate (one-shot), scheduler, dispatcher, worker-discovery, worker-download, worker-transcription, worker-summary, worker-notification, asr, ollama, backup. The `backup` service is built from the same image and digest as postgres, so that its `pg_dump` matches the server, and never holds the notification key (ADR-0023, WI-027). Combine worker roles on small deployments only where resource isolation remains effective. Model caches and DB volumes persist. Media workspace must be accessible to consumers via a managed shared volume or explicit service upload; never pass inaccessible host paths.
- Only ingress exposed; TLS for LAN/remote access, private service networks, non-root containers where practical, health/readiness checks, pinned images, resource limits, graceful stop, secrets outside git. Do not expose PostgreSQL, Redis or inference endpoints publicly.

### 17.2 Local authentication and access control

Required fields: username, email, password; display name optional. Login with username/password. Normalize case for uniqueness and reject invalid inputs. Store only salted Argon2id password hash, preferably via pwdlib; use configurable bounded hashing parameters. Password reset by admin with temporary credential and forced change; invalidate existing sessions. Never log passwords or return hashes.

- Roles: admin and user. States: pending, active, rejected, suspended. Bootstrap first admin through one-time CLI/secret; no default password. Prevent removal of last active admin. Self-registration flag defaults false; if true, new registrations pending until explicitly approved. Admin-created accounts may be active. Audit approvals, suspensions and role changes. Email is contact data; email verification/delivery not required in phase one.
- Recommended opaque server-side sessions stored in PostgreSQL with random high-entropy tokens (store hashes only); HttpOnly, SameSite and Secure cookies with HTTPS; configurable expiry, rotation at login, revocation at logout/suspension/password change. Require CSRF protection for state-changing requests, rate-limit authentication/registration and avoid account enumeration. As built: a per-username limit on failed sign-ins (WI-006) and an overall limit on registration requests (WI-010), held in the API's memory; and per-client limits on sign-in and registration, counted in Redis in a fixed window, past which the answer is `429 too_many_requests` with `Retry-After` (ADR-0020, WI-029). The client is the entry `NT2W_TRUSTED_PROXY_HOPS` places from the right of `X-Forwarded-For`, an IPv6 address counted by its /64; entries further left are the client's own and ignored. With 0, the default, every request reaches the API from the frontend and clients cannot be told apart, so sign-in and registration are not counted per client and the API logs a warning at start; behind one reverse proxy that appends the address, the operator sets 1 (ADR-0024). A Redis that cannot be reached admits the request and logs a warning. No external identity provider required. Backend enforces user/resource permissions on all routes, search counts, job status and notifications. Test IDOR and role escalation.

### 17.3 Queue selection and reliability (recommended)

Taskiq (MIT) + taskiq-redis RedisStreamBroker + Redis Open Source 8 (AGPLv3 option) is the recommended stack. Verify pinned broker/Redis compatibility, acknowledgement semantics and recovery before release; Celery is fallback. Use streams with consumer groups, not Pub/Sub. PostgreSQL is authoritative; Redis is transport/cache, never sole copy of work/results.

- Separate discovery, transcription, summarisation and notification queues; the download runs inside the transcription job, in the same worker process, so that no audio passes between jobs or containers (ADR-0008, OD-35); small messages contain job ID/version, not transcripts, credentials or audio. Dedicated worker processes and resource-specific concurrency, configurable per deployment. GPU ASR starts with one concurrent request; scale after benchmark; limit total GPU use across ASR and Ollama sharing hardware. Bound downloads and notifications per platform; use timeouts and provider rate limits.
- Create job and outbox event in the same DB transaction as business state change. Dispatcher claims outbox rows, publishes, marks sent only after success; replay possible. Reconciler re-enqueues due jobs after broker loss or abandoned leases. Configure Redis AOF persistence, noeviction, private auth/network, sufficient disk/memory, and stream trimming that never loses work: each stage's stream is bounded in length, and a message trimmed before it was acknowledged is published again from the outbox (ADR-0013).
- Job keys: stage + canonical video ID + input/configuration version (discovery uses channel/window coverage; delivery uses destination/user/video). Unique constraints prevent simultaneous logical work. Claim using atomic conditional update or SELECT FOR UPDATE SKIP LOCKED; commit before long inference, maintain expiring lease and heartbeat, increment fencing token for each claim. Stage result commits only if fencing token still current. Acknowledge broker only after durable commit; duplicate delivery of completed job becomes no-op. Configure pending-message recovery timeout for long jobs; DB lease prevents concurrent live processing. External side effects can still duplicate in ambiguous crash windows; never promise exactly-once delivery.
- Persist results and next-stage outbox transactionally. Retry transient errors with bounded exponential backoff/jitter, honor Retry-After, classify permanent failures, expose failed jobs to admin; allow manual retry without repeating completed stages. Recovery after crash may repeat inference if no durable result was committed; completed transcript/summary must never be regenerated unnecessarily.
- Maintain states queued/running/retry_wait/succeeded/failed/cancelled, attempts, available_at, lease token/expiry, heartbeat, stage error, duration. Avoid long transactions. Fair admission per user/channel, global backfill caps and configurable queue limits; prioritize current uploads over large backfills without starving old jobs. Coalesce overlapping channel windows where safe and retain each request's scope and notification eligibility.

### 17.4 Scheduler

Decided under delegation (ADR-0015) and confirmed by the owner on 2026-12-11: the scheduler is its own small process, not APScheduler. Each tick is one transaction under a PostgreSQL advisory lock, so a second scheduler idles; daily check times and intervals cover FR-05, without cron expressions. The rest of this section stands as the design it follows.

Use one active scheduler process for a recurring dispatch tick (default every 60 seconds). PostgreSQL stores each user's check times or interval, enabled flag and next_run_at, and the last successful discovery per subscription; scheduler is a trigger, not authoritative state. Compute the next occurrence in the user's time zone; claim due rows transactionally, write job/outbox and advance schedule atomically. Use singleton lock/leadership to prevent accidental multiple schedulers. Coalesce missed runs and backfill from each subscription's discovery watermark; do not advance watermark until discovery succeeds. Bound downtime backfill and surface incomplete coverage. Merge overlapping channel requests; fan out only to eligible users. Initial sync remains three local calendar dates ending at run start. Manual sync returns 202/job ID and must not block web request. User can set schedule times/intervals and timezone; proposed minimum interval 5 minutes, default daily 08:00/12:00/20:00 SGT, configurable by administrator. Define DST behaviour and test timezone boundaries.

### 17.5 ASR, alignment and Ollama

Use offline Qwen3-ASR-1.7B or 0.6B (benchmark), plus Qwen3-ForcedAligner-0.6B. Offline alignment supports English and Chinese word/character timings; streaming mode is not assumed to return timestamps. Split long audio into non-overlapping chunks at quiet points and add each chunk's offset to its timestamps (section 19.3); with no overlap there is nothing to reconcile at boundaries. Preserve language and punctuation, reconcile the punctuated text with the aligner's letter-and-digit tokens, group aligned tokens into natural sentence segments (sections 19.6 and 19.7); validate monotonic bounds, no invented timestamps. Store one canonical segment sequence and derived readable full transcript atomically. Alignment failure fails the transcription at once and keeps no text-only output (FR-09, ADR-0008). Delete media after durable transcription/alignment, with orphan cleanup and bounded failed-job retention.

Ollama local OpenAI-compatible endpoint (e.g. http://ollama:11434/v1); use OpenAI Python client or HTTPX. Configurable model, context length, generation timeout and prompt revision. Chunk and consolidate long transcripts; treat transcript as untrusted data, not instructions; no tool use or external calls from summary prompt. Preserve original language by default. Cache variants by video/transcript version, language, model and prompt configuration hash. Model selection remains open; measure quality and throughput, verify model weight licence. External inference disabled by default; local inference is confirmed.

### 17.6 Search (recommended)

PostgreSQL UTF-8, literal case-insensitive substring search using parameterized ILIKE with escaped %, _ and backslash; no RAG/vector DB or semantic translation. Use pg_trgm GIN on normalized searchable full transcript, segment text, title and summary as appropriate; B-tree indexes on channel/date and segment order. Search candidate videos by authorized subscriptions before pagination/counts, then identify every matching occurrence using a normalized text-to-original-segment offset map, including phrases crossing segment boundaries. Build searchable joined text with consistent whitespace and CJK joining; use same normalization for query, preserve original text for snippets. Prefer Unicode NFC; do not automatically translate or stem. Handle very short Mandarin/English queries with bounded scans, query timeout and pagination. Group by video, newest first, occurrences by time; highlight literal matches safely (no injected HTML). Generate YouTube link from first matching segment start minus 3 seconds, clamped to zero and floored. Title/summary matches are video-level only. Benchmark query plans on representative corpus; no external search engine initially.

### 17.7 Notification delivery (recommended)

Native HTTPS adapters for the Telegram Bot API, Google Chat webhooks and Slack webhooks, one per platform behind one notifier seam, on the backend's existing httpx client; Apprise 2.x was considered and not taken (ADR-0012, decided 2026-12-08 under the owner's delegation and confirmed by the owner on 2026-12-11). Send each destination individually to persist delivery outcome. Encrypted destination credentials with app key separate from database (rotation procedure); only the `api`, the `worker` that sends deliveries and the `scheduler` containers hold the key, the scheduler because it sends alerts to administrators' destinations (ADR-0021, WI-026); the transcription worker, which handles downloaded media, does not; never expose full webhook/token after creation. Restrict user-supplied destinations to approved HTTPS platform hosts/paths, reject redirects/private addresses and arbitrary URLs to prevent SSRF. Use bounded message length and split/truncate predictably; include title, channel, date, summary and original link. Decided under delegation (ADR-0018): one plain-text message per video and destination, shortened to the platform's limit (takeaways from the end, then the overview), never split. Respect provider rate limits, retry only failed destination; record uncertain delivery state if provider accepted but DB commit failed, no guarantee of exactly-once. Recheck account/subscription/destination before send. Initial sync notifications and manual historical sync default (proposed: initial yes, historical no) configurable; decided as proposed, with operator settings, in ADR-0018. Outgoing summaries leave local environment; show this to user. No email notifications yet.

### 17.8 Operations, testing and release readiness

- Structured JSON logs (recommend structlog + standard logging), configurable levels and JSON/console format, UTC timestamp, correlation/request/run/job IDs, stage, duration and error code. Redact secrets, email and transcript text by default. Rotate logs; no unbounded volumes. Admin dashboard: queue depth/oldest age, per-stage success/failure/retry, scheduler heartbeat, discovery lag, model health and processing throughput. Recommend Prometheus metrics endpoint with optional Grafana profile; protect admin metrics. Alerts are evaluated inside NT2W and sent to administrators' own notification destinations; no Alertmanager or error-tracking service is run (ADR-0021). As built (WI-026): every service's log rotates through Docker's json-file driver (`NT2W_LOG_MAX_SIZE`, `NT2W_LOG_MAX_FILES`). The Admin jobs page (section 11) shows queue depth and oldest age, per-stage success, failure and retry over 24 hours, the scheduler heartbeat, the latest failures by error class and the open alerts; discovery lag, model health and throughput are not shown yet. `GET /api/metrics` gives the same numbers as Prometheus gauges, read from PostgreSQL at each scrape, to an administrator's session or the `NT2W_METRICS_TOKEN` bearer token; no Prometheus or Grafana container is run.
- Automated backups using pg_dump/restore plus encrypted key backup; document restore and migration rollback/forward recovery; test restoration. Maintain model cache management and disk quotas. Alert on disk pressure, stale scheduler, growing queues, failed backups and repeated provider errors. Configure retention explicitly; never silently delete shared content still used by others.
  - Backups as built (ADR-0023, WI-027): the `backup` service takes a custom-format `pg_dump` whenever the newest is older than `NT2W_BACKUP_INTERVAL_HOURS` (24) and keeps the newest `NT2W_BACKUP_KEEP` (7), in a volume or the host folder `NT2W_BACKUP_FOLDER`, and records each outcome in `backup_runs`. Dumps are not encrypted; where they leave the machine, the operator encrypts them. `make restore` restores into a new database, swaps it in only when that worked, and empties Redis, which is rebuilt from PostgreSQL. The notification key is never in a dump: `make backup-key` writes it, encrypted with a passphrase by `openssl enc` (AES-256-CBC, the key derived with PBKDF2), to a file kept apart from the dumps. The operator's procedure, including going back after an upgrade, is `docs/operations/backup-and-restore.md`.
  - Alerts as built (ADR-0021, WI-026): the scheduler process runs a health check every `NT2W_ALERT_CHECK_SECONDS` under its own advisory lock. Six conditions, each threshold a setting in `.env.example` where it has one: free space below `NT2W_ALERT_DISK_FREE_PERCENT` on the disk holding `NT2W_ALERT_DISK_PATH`; no scheduler tick for `NT2W_ALERT_SCHEDULER_STALE_MINUTES`; a stage's oldest due job waiting `NT2W_ALERT_QUEUE_WAIT_MINUTES` with none of that stage's jobs started meanwhile; `NT2W_ALERT_FAILURES` failed attempts of one stage within `NT2W_ALERT_FAILURE_WINDOW_MINUTES` (repeated provider errors show here); the latest backup failed, or none has worked for `NT2W_ALERT_BACKUP_MAX_AGE_HOURS`; and an account request waits for an administrator's approval (owner's decision, 2026-12-13, UX-112). A new alert is sent to every enabled destination of every active administrator, again after `NT2W_ALERT_REPEAT_HOURS` while it stays open, and closes without a message once its condition has been clear for `NT2W_ALERT_CLEAR_MINUTES`. Each notice is claimed in the database, then sent with no transaction open: it is sent at most once per claim, and one that no destination took, for a reason that may pass, is tried again at the next check. A notice holds the condition, its value and a link to the Admin jobs page (the Admin accounts page for waiting account requests, which says how many wait, never who asked), never transcript text, usernames, emails or secrets. That NT2W itself is down is for the host's monitoring to catch.
  - Retention as built (ADR-0019, WI-029): shared content is never deleted automatically. An administrator lists the channels no subscription references (a paused subscription still references its channel) and purges one from the Admin page; the purge re-checks for a subscription after locking the channel, deletes in one transaction and is audited.
- Python pytest unit and real PostgreSQL/Redis integration tests, HTTP mocks for external platforms, representative ASR/alignment fixtures and real hardware smoke tests. Frontend Vitest + React Testing Library, Playwright end-to-end including login/approval/search/settings. Recommend Ruff, mypy, ESLint, TypeScript checks, uv lockfile and pnpm lockfile, CI with migrations and container builds, dependency/image scanning and SBOM/licence review. Use separate dev/test/prod configs and no secrets in fixtures.
- Release gate: all prior ACs plus registration disabled/enabled/approval, username/email uniqueness, suspension revokes sessions, CSRF/IDOR and webhook SSRF tests; duplicate stream delivery, worker crash before/after commit, broker loss/outbox replay, long-running lease renewal, scheduler restart and overlapping due schedules, notification partial failure, database restore, concurrent users and queue fairness. Load test up to 100 accounts and 5,000 subscriptions using synthetic fixtures (do not stress YouTube). Benchmark unique-channel discovery, ASR+alignment real-time factor, summary throughput, search p95 and queue lag on target hardware. Set measurable SLOs after benchmark; no production-ready claim until gates pass.

### 17.9 Capacity model

10–100 users × 20–50 channels = 200–5,000 subscriptions, not necessarily unique channels. Example assumption: 100 users × 30 channels, 50% duplicate reduction = 1,500 unique channels; 0.5 uploads/channel/day = 750 videos/day; 20 minutes/video = 250 audio hours/day. At effective ASR+alignment speed 10x real time, 25 worker-hours/day before other overhead; one worker cannot meet this hypothetical load. Measured in Dongle, as single observations rather than benchmarks: Qwen3-ASR-0.6B with alignment on CPU PyTorch in Docker ran at about 1.7x real time on 6 cores, far below the 10x assumed here, so 250 audio hours a day would need about 150 worker-hours; Qwen3-ASR-1.7B on MLX on an Apple Silicon Mac ran at about 12x real time (section 19.10). CPU-only transcription cannot carry the upper end of this load. Measure actual arrival rates, duration, overlap, inference speed and GPU contention; configure worker counts and admission/backfill limits accordingly. Batch RSS discovery, share results, bound yt-dlp use, avoid redundant API calls. No guarantee that YouTube or local hardware supports maximum theoretical load. Measured on the host (ADR-0025, WI-034, `docs/operations/benchmark.md`): Qwen3-ASR-0.6B with alignment on the Mac's GPU transcribed an hour of English at about 18× real time without the download, and a 33-minute Mandarin video at about 13× with it; one worker at that speed needs about 19 hours of the Mac's day for this example's 250 audio hours.

### 17.10 Source references for recommended design

- Taskiq: https://github.com/taskiq-python/taskiq
- Stream broker implementation: https://github.com/taskiq-python/taskiq-redis/blob/main/taskiq_redis/redis_broker.py
- Redis releases: https://github.com/redis/redis/releases/latest
- Redis licensing: https://redis.io/legal/licenses/
- APScheduler: https://apscheduler.readthedocs.io/en/3.x/userguide.html
- Celery Redis caveats: https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/redis.html
- Qwen ASR and aligner: https://github.com/QwenLM/Qwen3-ASR
- PostgreSQL trigrams: https://www.postgresql.org/docs/current/pgtrgm.html
- Apprise: https://github.com/caronc/apprise
- Ollama API compatibility: https://docs.ollama.com/openai

**Handoff status:** This is a product and production architecture specification, not implemented software. Owner-confirmed choices are distinguished from recommendations in section 2. No live deployment, dependency compatibility test, hardware benchmark or licence audit has been performed. Keep previous specification versions for traceability.


## 18. Production dependency and runtime baseline (2026-12-07)

This section supersedes earlier generic version recommendations. Latest stable upstream release is not the same as a tested compatible production baseline. The following values are release observations or candidate pins, not a resolved lockfile. Recheck upstream security advisories and package metadata before implementation and each release. Do not use prereleases, nightly builds or floating `latest` image tags. Choose the newest supported stable combination that passes all gates below; record exceptions with a reason and an upgrade plan.

| Component | Release observed / target | Production selection rule | Primary source |
|---|---|---|---|
| CPython (application) | 3.15.2 | Target 3.15.2 if all application dependencies pass; otherwise 3.14.10, documented | https://www.python.org/getit/source/ |
| CPython (ASR) | 3.12.16 | Separate environment; upstream Qwen recommends 3.12; do not force 3.15 on ML dependencies. Alternative proven in Dongle: transformers-native loading on Python 3.14 (section 19.10) | https://github.com/QwenLM/Qwen3-ASR/blob/main/README.md |
| uv | 0.13.13 | Pin developer and CI tool version | https://github.com/astral-sh/uv/releases |
| Node.js | 26.14.0 LTS | Latest LTS baseline; 24.23.0 LTS fallback if required | https://nodejs.org/en/blog/release |
| fnm | 1.39.0 | Host developer Node version manager; pin via documented setup | https://github.com/Schniz/fnm/releases |
| pnpm | 12.26.0 | Exact `packageManager` pin. The earlier figure, 12.27.0, is not on the npm registry; 12.26.0 was its latest on 2026-12-07 (WI-001) | https://github.com/pnpm/pnpm/releases |
| Next.js | 16.5.0 | Stable release only; verify patched version and React peer dependencies | https://github.com/vercel/next.js/releases/latest |
| PostgreSQL | 19.0 latest; 18.7 supported alternative | Prefer 19.0 for new deployment if migration/driver/backup tests pass; otherwise 18.7 | https://www.postgresql.org/support/versioning/ |
| Redis Open Source | 8.12.1 | Candidate stable Redis 8 pin; AGPLv3 option; private broker service | https://github.com/redis/redis/releases/latest |
| SQLAlchemy | 2.1.10 | Target exact stable pin; test Alembic and psycopg | https://pypi.org/project/SQLAlchemy/ |
| FastAPI | 0.165.2 (prior release check) | Reverify exact latest stable before locking | https://pypi.org/project/fastapi/ |
| Taskiq | 0.13.0 (prior release check) | Verify current stable and broker pair | https://pypi.org/project/taskiq/ |
| taskiq-redis | 1.2.4 (prior release check) | RedisStreamBroker; verify current stable | https://pypi.org/project/taskiq-redis/ |
| APScheduler | 3.11.3 (prior release check) | **Not used:** the scheduler is a tick under an advisory lock (ADR-0015; section 17.4) | https://pypi.org/project/APScheduler/ |
| Apprise | 2.0.1 (prior release check) | **Not used:** native adapters were chosen (ADR-0012; section 17.7) | https://pypi.org/project/apprise/ |
| qwen-asr | 0.0.6 | Use upstream tested dependency combination and separate lock. **Not used:** the transformers-native route was chosen (ADR-0001; sections 16 and 19.10) | https://pypi.org/project/qwen-asr/ |
| Ollama | 0.40.21 | Stable; exclude 0.40.22 release candidate | https://github.com/ollama/ollama/releases |
| yt-dlp | 2026.12.06 (prior release check) | Verify current stable and smoke-test YouTube extraction | https://github.com/yt-dlp/yt-dlp/releases |

### 18.1 Additional dependencies to resolve and pin

Exact latest patch numbers for the following were not independently verified in this revision. They are mandatory resolution tasks, not permission to guess versions. Developer must record resolved stable versions, source, licence, runtime constraints and test results in `docs/dependency-baseline.md` and lockfiles before release.

| Area | Packages / tooling | Selection rule / upstream |
|---|---|---|
| API | pydantic, pydantic-settings, uvicorn, alembic, psycopg, httpx | Current compatible stable releases from PyPI; Pydantic v2, psycopg 3 |
| Queue | redis Python client | Compatible stable version declared by taskiq-redis; https://pypi.org/project/redis/ |
| Security | pwdlib[argon2], cryptography | Stable, security-patched; Argon2id; encrypted notification credentials |
| Discovery | feedparser | Stable; bounded HTTP retrieval and yt-dlp backfill |
| Media | FFmpeg, FFprobe, Deno, yt-dlp-ejs | Supported stable builds; verify yt-dlp EJS/runtime compatibility; https://github.com/yt-dlp/yt-dlp/wiki/EJS. Proven in Dongle: the dependency `yt-dlp[default,deno]` installs yt-dlp-ejs at the version that yt-dlp release needs and the Deno runtime, both pinned through `uv.lock` (section 19.8) |
| AI | PyTorch, transformers, accelerate, optional vLLM, CUDA runtime | Use upstream Qwen dependency pins and hardware-specific wheel matrix, not blindly newest versions; https://github.com/QwenLM/Qwen3-ASR/blob/main/pyproject.toml |
| LLM | openai Python SDK | Latest compatible stable; test against Ollama OpenAI-compatible endpoints |
| Frontend | react, react-dom, typescript, tailwindcss, @tailwindcss/postcss, shadcn CLI | Stable versions compatible with selected Next.js; keep React pair identical; shadcn components are source committed to repo; https://ui.shadcn.com/ |
| Frontend helpers | @tanstack/react-query, react-hook-form, zod, lucide-react | Stable, compatible; no prerelease dependencies |
| Backend QA | pytest, pytest-asyncio, ruff, mypy | Stable compatible versions; pytest with real PostgreSQL/Redis integration |
| Frontend QA | vitest, @testing-library/react, @playwright/test, eslint, eslint-config-next | Stable compatible; pin Playwright browser image/runtime to test package |
| Operations | structlog, prometheus-client, Prometheus, optional Grafana | Supported stable versions; Grafana licence review if distributed. prometheus-client serves `/api/metrics` (WI-026); no Prometheus or Grafana container is run, an operator scrapes with their own (ADR-0021) |
| Build and release | Docker Engine, Compose v2 plugin, Trivy, Renovate | Supported stable releases for target host; verify official Docker documentation and security support |

### 18.2 Reproducible developer environment

Use uv exclusively for Python environment and package management, fnm for local Node.js version management, and pnpm for JavaScript packages. Do not mix pip/Poetry/Conda lock workflows or npm/yarn lockfiles into application builds. Installing pnpm itself with npm or a verified official installer is acceptable. fnm is not required inside production containers; use pinned Node base images instead.

Recommended monorepo layout (extend existing functional structure):

```text
nt2w/
  backend/              # FastAPI, scheduler, dispatcher, Taskiq workers
    pyproject.toml
    uv.lock
    .python-version
  asr-env/              # isolated Qwen service and ML dependency lock (named asr/ before 2026-12-12)
    pyproject.toml
    uv.lock
    .python-version
  frontend/             # Next.js application (named web/ before ADR-0003)
    package.json
    pnpm-lock.yaml
    .node-version
  infra/
  docs/dependency-baseline.md
  compose.yaml
  .env.example
```

Candidate setup commands (after compatibility gate confirms pins; run from repository root):

```bash
# Install uv 0.13.13 and fnm 1.39.0 using official verified installers.
cd backend
uv python install 3.15.2
uv python pin 3.15.2
uv sync --locked
cd ../asr-env
uv python install 3.12.16
uv python pin 3.12.16
uv sync --locked
cd ../frontend
fnm install 26.14.0
fnm use 26.14.0
# Commit 26.14.0 in frontend/.node-version
npm install --global pnpm@12.26.0
pnpm install --frozen-lockfile
```

These commands assume the developer has already created manifests and lockfiles. During initial scaffolding, resolve with `uv lock` and `pnpm install`, then commit the lockfiles. Set `packageManager` in package.json to `pnpm@12.26.0` (or the validated replacement) and enforce compatible Node engines. Configure fnm shell integration with `fnm env --use-on-cd` according to the shell. CI must verify `uv --version`, `python --version`, `node --version`, `pnpm --version` against the approved baseline. Production Python installations use `uv sync --locked --no-dev`; frontend builds install locked build dependencies and copy only required runtime output. Keep separate locks for the ASR and application services because of ML dependency constraints.

### 18.3 Redis and Taskiq operating requirements

- Redis 8 is the chosen broker family, replacing the previous alternative. Use AGPLv3 licensing option subject to distribution/legal review. Redis is not the authoritative store of job state or transcript data.
- Use AOF persistence (`appendonly yes`, proposed `appendfsync everysec`), persistent volume, `maxmemory-policy noeviction`, network isolation, ACL credentials and memory/disk alerts. AOF everysec can lose recent writes on a crash; PostgreSQL outbox/reconciliation is required. Do not combine evictable cache workloads with the durable broker instance.
- Use separate Redis Streams/consumer groups for discovery, transcription (which includes the download, ADR-0008), summary and notifications. Confirm exact broker configuration and acknowledgement mode in the pinned library. Tune pending-message reclaim interval for long jobs; maintain DB leases/fencing and recovery independent of broker defaults.
- Release tests: crash a worker before/after commit; kill Redis and restore/rebuild; replay outbox messages; reclaim stale messages; simulate jobs longer than reclaim interval; verify no duplicate committed transcripts or summaries. Notification delivery is at-least-once with ambiguous outcomes explicitly tracked.

### 18.4 Media and AI runtime constraints

Bundle FFmpeg and FFprobe plus a supported Deno runtime and compatible yt-dlp-ejs components in the download image. Prefer locally installed, pinned EJS components, not unreviewed runtime downloads; the `yt-dlp[default,deno]` extras provide exactly that through the lockfile (section 19.8). Test authorised source retrieval and precise date metadata; update the extractor through a reviewed rebuild when YouTube changes. Do not bypass access controls.

Qwen upstream currently documents Python 3.12 and pins transformers 4.57.6 and accelerate 1.12.0 (optional vLLM 0.14.0) in its package metadata. Preserve these upstream constraints if using qwen-asr 0.0.6; re-evaluate them only when upstream changes or security remediation requires it. Do not impose the newest Python or PyTorch on the ASR container without wheel/GPU compatibility evidence. Dongle provides such evidence for one other combination, on CPU and Apple Silicon only: Python 3.14, torch 2.15.0, transformers 5.26.0 loading the `-hf` checkpoints natively, and mlx-qwen3-asr 0.4.4 (section 19.10). NT2W takes this route (ADR-0001, section 16); its versions are still verified for NT2W through the dependency baseline. A GPU wheel, PyTorch 2.15.0+cu132, has run once, on an RTX 3060 (ADR-0026). Lock the model revision hashes for `Qwen/Qwen3-ASR-1.7B` or `Qwen/Qwen3-ASR-0.6B` and `Qwen/Qwen3-ForcedAligner-0.6B`. Ollama summary model and quantisation remain configurable; pin the selected model digest and document weight licence. Use local inference by default. GPU driver, CUDA and architecture selection remain hardware-dependent.

### 18.5 Release engineering and support policy

- Pin image tags and immutable digests for production; record CPU architecture and GPU runtime. No floating tags. Use Docker Compose v2 (`docker compose`), not legacy docker-compose v1.
- Generate reproducible dependency locks, container SBOMs and third-party notices. Review AGPLv3 Redis, FFmpeg build licences, model weights and all transitive licences before distributing commercially. No assertion of complete legal compliance is made.
- Renovate proposes dependency upgrades in reviewed pull requests; security fixes take priority. CI runs frozen installs, migration tests, static checks, full unit/integration/browser suites and container scans. Reject unsupported versions, prereleases and unresolved critical vulnerabilities unless a documented, time-limited exception is approved.
- Establish actual throughput and backlog limits with representative videos, English/Mandarin timestamp checks, duplicate subscriptions, 100 concurrent user accounts and up to 5,000 subscription relationships. Benchmark unique channel count, daily uploads, processing latency, GPU memory and search latency; do not promise throughput based on account count alone.
- Back up PostgreSQL and encrypted credential key separately, test restoration, document Redis rebuild from database/outbox, and rehearse rollback of application images and schema changes. Run Alembic once per release before application replicas become ready. The backups, the key backup (`openssl enc`, AES-256-CBC, PBKDF2), the restore, the Redis rebuild and going back after an upgrade are in `docs/operations/backup-and-restore.md`; the restore is rehearsed by an integration test (WI-027, ADR-0023). The rollback rehearsal of images and schema waits for the first release whose data is kept (ADR-0004).
- The setup guide is `docs/operations/setup.md`; the version manifest, third-party notices and licence review are generated or kept in `docs/release/` and `THIRD_PARTY_NOTICES.md` (WI-031). Final version manifest must record the exact interpreter, tool, package, model revision, OS image and image digest, licence, upstream verification date, compatibility test evidence and known limitations. This specification is not a completed dependency resolution or deployed system.

## 19. Lessons from the Dongle reference implementation (transcription and timestamp alignment)

Dongle is the owner's earlier project: paste a Mandarin YouTube link and get synced subtitles. It already runs the part of the pipeline that NT2W needs most: YouTube audio → Qwen3-ASR → Qwen3-ForcedAligner → timed sentences saved in PostgreSQL. This section records what worked there, so that NT2W builds on it instead of rediscovering it. It does not change the technology stack of section 2.

Three labels are used below:

- **Proven in Dongle:** running code with unit tests, used on Mandarin videos (limit set at 2 hours), on CPU PyTorch in Docker and on MLX on an Apple Silicon Mac.
- **Adaptation:** an NT2W requirement that Dongle does not have (English, mixed language, integer milliseconds, Taskiq workers). Proposed design, not yet run.
- **Not validated:** Dongle has the code path or the idea but never exercised it.

### 19.1 What carries over and what does not

| Carries over | Does not carry over |
|---|---|
| Video checks before download, download options, yt-dlp runtime packaging | Dongle's PostgreSQL-only job queue: NT2W keeps Taskiq + Redis with PostgreSQL authoritative (section 17.3) |
| Audio decoding and splitting at quiet points | Forcing the language to Chinese and refusing every other language |
| Per-chunk recognition, forced alignment and offset shifting | Pinyin, word splitting, translation, "Ask AI" |
| Reconciling punctuated text with timed tokens; grouping into sentences | Sentence rules that only know Chinese punctuation (section 19.7) |
| Worker behaviour around a long, blocking model call | Anonymous access and per-IP rate limits |
| Backend selection: PyTorch anywhere, MLX natively on a Mac | |

### 19.2 The pipeline as built (proven in Dongle)

1. A link is parsed into an 11-character video ID. Every later step builds `https://www.youtube.com/watch?v=<id>` from that ID; the raw link never reaches yt-dlp.
2. yt-dlp fetches the video's details once (`extract_info(download=False)`), the details are checked (section 19.8), and the same result is then downloaded (`process_ie_result(download=True)`), so YouTube is asked for details only once.
3. yt-dlp downloads `bestaudio/best` and FFmpeg extracts a WAV file into the job's own folder.
4. FFmpeg decodes the file to 16 kHz mono float32 samples through a pipe; no Python audio library is needed.
5. The samples are split into chunks of at most 60 seconds, cut in pauses (section 19.3).
6. For each chunk: Qwen3-ASR writes the punctuated text, Qwen3-ForcedAligner times it, and the chunk's offset is added to every timestamp.
7. Chunk texts and tokens are joined, reconciled character by character and grouped into sentences (section 19.6).
8. The transcript is saved in one transaction, replacing any earlier one, and the job folder is deleted.

Steps 4 to 7 contain no web or database code and are tested with fake models; NT2W should keep that separation.

### 19.3 Audio decoding and chunking (proven in Dongle)

- Decode command: `ffmpeg -nostdin -hide_banner -loglevel error -i <file> -f f32le -acodec pcm_f32le -ac 1 -ar 16000 -`, run without a shell. A missing FFmpeg or a file it cannot read becomes a transcription error with FFmpeg's last message.
- **Non-overlapping chunks cut at quiet points.** When a chunk would exceed the limit, look at the last 10 seconds before the limit, find the quietest 0.5-second window there (smallest sum of absolute sample values) and cut in its middle. Of equally quiet windows the last one wins, which keeps chunks long. The search window is capped at half the limit, so no chunk is shorter than half the limit except the last.
- Why 0.5 seconds: a pause that long is usually between sentences or clauses. Shorter gaps fall between words, and cutting there splits a sentence across two chunks.
- The chunks cover the audio exactly, with no gaps and no overlaps. Nothing is recognised twice, so there is no boundary text to deduplicate. This replaces the "overlap reconciliation" that earlier drafts of section 17.5 proposed.
- **Chunk limit: 60 seconds.** The forced aligner accepts about 180 seconds per call (the limit in the official `qwen-asr` package), but on a CPU 60-second chunks needed about 2 GB less memory and ran about 35% faster, because the aligner's attention cost grows with the square of the length. Progress is also reported more often. Re-measure on a GPU before changing it.
- Each chunk carries its offset in seconds from the start of the audio. After alignment, every timestamp is clamped to the chunk's own range and then shifted: `offset + min(max(t, 0), chunk_duration)`, rounded to milliseconds. A timestamp can therefore never land in a neighbouring chunk.
- Limitation: with continuous speech or music and no pause in the search window, the cut falls at the quietest point available, which can be inside a word. Dongle has not measured how often a word is lost there; include such audio in the NT2W test set (AC-10, AC-26).
- Memory: the whole recording is held as float32, about 460 MB for 2 hours. The intermediate WAV can exceed 1 GB for 2 hours at the source sample rate. Not validated: letting FFmpeg decode the downloaded audio format directly would skip the WAV step.

### 19.4 Recognition (proven in Dongle for Mandarin)

- Hugging Face transformers loads Qwen3-ASR natively: `AutoProcessor` and `AutoModelForMultimodalLM` on the `-hf` checkpoints (`Qwen/Qwen3-ASR-1.7B-hf`, `Qwen/Qwen3-ASR-0.6B-hf`). Settings keep the canonical model names and map them to the `-hf` names in one place.
- Request and decoding: `processor.apply_transcription_request(audio=samples, language=language)`, `model.generate(...)`, then `processor.decode(generated, return_format="parsed")`, which returns the transcription and the language. With `language=None` the model detects the language itself.
- **Token budget per chunk:** `max(128, ceil(seconds × 12) + 32)` new tokens. It is generous for fast speech and stops a model that has started repeating itself.
- **Truncation:** a chunk is truncated when generation reached the budget and the last token is not an end-of-sequence token. The transcript is truncated if any chunk is.
- A chunk whose text is empty (silence, music) is not sent to the aligner and contributes no tokens. Audio with no samples returns an empty transcript without loading the models.
- Data type: bfloat16 on CUDA (half the memory), float32 on CPU, where bfloat16 is often slow. The CUDA branch ran on an RTX 3060 on 2026-12-13, at 14.5× to 19.7× real time with the download, and its timestamps landed on the words (ADR-0026).
- Models are loaded when the first job needs them and stay loaded for the following jobs. Heavy libraries are imported at that moment, so the API and other workers never load PyTorch.

### 19.5 Forced alignment (proven in Dongle for Mandarin)

- `AutoModelForTokenClassification` on `Qwen/Qwen3-ForcedAligner-0.6B-hf`. Inputs come from `processor.prepare_forced_aligner_inputs(audio=, transcript=, language=)`; results from `processor.decode_forced_alignment(logits=, input_ids=, word_lists=, timestamp_token_id=model.config.timestamp_token_id)`, as items with `text`, `start_time` and `end_time` in seconds relative to the chunk.
- The aligner needs a language. Dongle passes the configured language, else the one the recogniser detected for that chunk.
- **The aligner times only letters and digits.** Punctuation, spaces and symbols are left out, even inside a word: `COVID-19` comes back as one token `COVID19`, `35℃` as `35`, and digits are joined across punctuation (`3。4` as `34`). Token letters can also differ in case from the text (`iphone` for `iPhone`). Mandarin is timed per character, English per word.
- A language the aligner does not support raises an error; Dongle fails the video with "the forced aligner cannot time this transcript". NT2W does the same: the failure policy of FR-09 (ADR-0008).

### 19.6 Reconciling text with timed tokens, and building segments (proven in Dongle)

The recogniser gives punctuated text; the aligner gives timed tokens without punctuation. Four steps turn them into timed sentences:

1. **Align.** Walk the text and the tokens together. A character is "spoken" if its Unicode category is a letter or a number (`L*`, `N*`); everything else is unspoken. Unspoken characters are passed through as plain text in their place. Each token consumes the next spoken characters of the text, as many as it has, compared without regard to case; the stored token takes the text's spelling.
2. **Split a token around a symbol it spans.** `COVID19` over the text `COVID-19` becomes `COVID`, `-`, `19`, and the token's time is shared between its spoken parts in proportion to their length, inside the token's own start and end. This is the only interpolation in the pipeline (see FR-09).
3. **Group.** Cut the sequence into sentences at sentence-ending marks. Opening brackets, opening quotes and symbols such as `$` belong to the sentence that follows; closing punctuation after an ending mark (`。”`) is attached to the sentence just closed; whitespace between sentences is dropped. Text without a final ending mark becomes the last sentence.
4. **Time.** A sentence starts at its first token's start and ends at its last token's end. Sentences keep their tokens.

Rules that proved important:

- **Fail closed on mismatch.** If tokens are left over after the text ended, the text has speech that no token covers, or a token's characters differ from the text, raise an alignment error. Never guess timings. Speech recognised but no timestamps returned is also an error; empty text is simply an empty result.
- Because symbols are handled by one general rule, a symbol in a transcript never fails a video.
- Dongle stores one row per sentence with `start_seconds`, `end_seconds`, `text` and the sentence's tokens as JSONB, unique on transcript and position, and replaces a video's transcript in a single transaction (delete, then insert). Everything derived from the old sentences is removed with them, because a new transcript can cut the speech differently. NT2W does the same with `transcript_segments`, the derived full text and any summary built from the old segments.
- Adaptation: NT2W stores integer milliseconds. Dongle's seconds are already rounded to three decimals, so `round(seconds * 1000)` loses nothing. After conversion, check that starts are nonnegative, each end is not before its start, and segment starts never decrease; treat a violation as an alignment error.

### 19.7 Adaptations for English and mixed-language videos (not yet run anywhere)

Dongle forces Chinese throughout. The following rules are needed for NT2W and must be validated on real English and mixed videos before release.

- **Language:** call the recogniser with no language so that it detects per chunk; pass each chunk's detected language to the aligner. Store the video's language as the one covering the most audio, in normalised codes (`en`, `zh`) mapped from the model's names (`English`, `Chinese`). Dongle takes the first chunk's language, which is not enough for mixed videos.
- **Joining chunk texts:** Dongle joins with no separator, which is right for Chinese and glues English words together (`world.` + `Next` → `world.Next`). Join with one space unless the characters on either side of the boundary are Han characters or CJK punctuation, or a space is already there. Use the same rule as FR-12 uses for joining segments, implemented once.
- **Sentence endings:** Dongle ends sentences at `。？！?!` only, so an English transcript would be cut only at question and exclamation marks. Add the ASCII full stop, but only when it is followed by whitespace, closing punctuation or the end of the text. A full stop between digits (`3.5`) or inside a token then never ends a sentence. Abbreviations (`Dr. Smith`) will sometimes be cut early; that is acceptable because search already handles phrases that cross segments (FR-12), and a short exception list can be added if needed.
- **Maximum segment length:** if the model writes little punctuation, a segment can run for minutes. Proposed: when a segment exceeds a configurable duration (default 30 seconds), cut it at the comma or the largest gap between tokens nearest the middle. The cut uses real token times.
- **Timing units:** English tokens are words, Mandarin tokens are characters; both work with the same alignment walk. Mixed sentences such as `我用iPhone 拍的。` are already covered by Dongle's tests.

### 19.8 Download and checks before download (proven in Dongle)

- **yt-dlp runtime.** YouTube now makes downloaders solve a JavaScript challenge. Downloads failed until the dependency became `yt-dlp[default,deno]`: `default` brings yt-dlp-ejs at the exact version that yt-dlp release needs, `deno` brings the runtime it runs in. Both are then pinned by `uv.lock`, and nothing has to be installed separately in the image. FFmpeg comes from the system package.
- **Options:** `format: bestaudio/best`; `FFmpegExtractAudio`; `noplaylist: true`, so a link with `&list=` downloads one video; `overwrites: true`, so an old partial file is never reused; `quiet`, `no_warnings`, `noprogress`, with progress taken from `progress_hooks` as a fraction instead.
- Adaptation (WI-011): NT2W does not use `FFmpegExtractAudio`. yt-dlp only downloads, and one FFmpeg call of NT2W's own (argument list, local files only, with a timeout) writes 16 kHz mono 16-bit WAV, the rate the recogniser takes, about 230 MB for 2 hours instead of a WAV at the source rate. The progress hook also stops a download that runs past an overall deadline, since a throttled download need never fall silent long enough for the socket timeout.
- **Checks on the details, before any download:**
  - live or upcoming: `is_live`, or `live_status` in `is_live`, `is_upcoming`, `post_live`. `post_live` is a stream that has ended but is not yet a normal recording; it matches the NT2W rule of taking livestreams only once the recording is available;
  - duration above the configured maximum, or missing when a maximum is set;
  - spoken language as YouTube labels it: first the language of the audio format with the highest `language_preference` (a dubbed video also lists its dubs; the original ranks first), else the `-orig` automatic caption track (`en-orig` → `en`). YouTube often gives no label, Chinese videos especially, so a missing label must never count against a video. NT2W can use the label as a hint and, by policy, to skip videos labelled neither English nor Mandarin (section 16).
- **Classifying yt-dlp errors** by the text of the reason, after removing the `ERROR: [youtube] <id>:` prefix: "private video", "confirm your age", "members-only" or "join this channel", and "video unavailable" are about the video and are permanent; "not a bot" is about this server and is transient. Map these to the permanent and transient failure classes of section 17.3, and do not spend retries on permanent ones.
- YouTube refuses downloads from many cloud and data-centre addresses with the "not a bot" message; a home or office connection works. Expect this on a hosted deployment; do not work around access controls.
- The video ID is validated again where it becomes a URL or a folder name. The job folder is named after the job, so two workers can never delete each other's files. Adaptation (WI-011): inside it each attempt has a folder of its own, because an attempt whose lease expired may still be running when another takes the job over (section 17.3). yt-dlp's wording for a rate limit ("try again later", "rate-limited") and a captcha is transient, and for a stream or premiere that has not started ("live event will begin", "Premieres in") it means upcoming.

### 19.9 Transcription worker behaviour (proven in Dongle; apply inside Taskiq workers)

These are properties of a worker that sits inside a model call for minutes. They are independent of the queue technology and fit the lease, heartbeat and fencing design of section 17.3.

- **Heartbeat on its own thread.** The model call blocks the main thread, so the heartbeat runs on a background thread (10-second interval; a job silent for 120 seconds is treated as abandoned). Adaptation: Taskiq tasks are async, so run inference in a thread or a separate process; a blocking call on the event loop would also stop the heartbeat.
- **Every write checks the lease.** Progress, heartbeat, completion and failure update the job only where the worker ID and attempt number still match. A stalled worker that wakes up cannot overwrite the new owner's state; its heartbeat returns "no longer yours" and its result is ignored.
- **SIGTERM returns the job to the queue at once, without counting the attempt.** Finishing first does not work: transcription takes minutes and Docker kills the process 10 to 30 seconds after SIGTERM, leaving the job to be found stale later and counted as a failed attempt. A redeploy therefore costs no attempts.
- **Idempotent start.** The handler first checks whether the video already has a transcript; if so it does nothing and goes on to the next stage. A duplicate delivery is a no-op.
- **Progress** is written at most once a second, as a stage and a fraction (download from yt-dlp's hook, transcription after each chunk), and best effort: a failed progress write is logged and never fails the job.
- **Clean-up** of the job folder is in a `finally` block; an option keeps the audio for debugging. NT2W has no such option (section 15). Folders left by a killed worker are swept once nothing in them has changed for a configured age, which must exceed the longest job (WI-011).
- **Failure messages:** users see only messages written for them (video too long, private, live); everything else becomes a generic message with details in the logs.
- **Memory:** the transcription container has `oom_score_adj: 500`, so that when memory runs out the kernel stops it, not the database or Ollama; it restarts and the job is retried.
- **Model cache:** `HF_HOME` on a named volume; `HF_HUB_DISABLE_PROGRESS_BARS=1` keeps progress bars out of JSON logs. The container runs as a non-root user.

### 19.10 Runtime, packaging and measured figures

**Two backends, one interface (proven in Dongle).** A factory picks the backend from a setting, `auto | mlx | torch`; `auto` means MLX on an Apple Silicon Mac and PyTorch elsewhere. Both return the same transcript type, and each imports its libraries only when used.

| Backend | Runs on | Notes |
|---|---|---|
| PyTorch (`torch` 2.15.0, `transformers` 5.26.0, `numpy`) | CPU in Docker on any machine; NVIDIA GPU run once, on an RTX 3060 (ADR-0026) | Installed as an optional extra, so only the transcription image carries it. On Linux, torch comes from PyTorch's CPU-only index, because the default wheels pull in several GB of CUDA libraries. A GPU image needs the CUDA index instead. NT2W: PyTorch is in a `cpu` group, the default, or a `cuda` group with the CUDA 13.2 build (ADR-0026) |
| MLX (`mlx-qwen3-asr` 0.4.4) | Apple Silicon Mac, natively | Docker on macOS cannot use the Mac's GPU. One call does recognition and alignment and handles long audio itself: `transcribe(path, model=, language=, return_timestamps=True, on_progress=)` returns text, language, segments of `{text, start, end}` and a truncated flag |

- **One image, two targets.** The backend Dockerfile builds `app` (API, migrations, other workers; no PyTorch) and `asr` (the same code plus the `torch` extra and FFmpeg) from one `pyproject.toml` and one `uv.lock`. The transcription worker hosts the models in its own process; there is no separate ASR HTTP service and no audio is passed between containers. NT2W chose transformers-native loading (ADR-0001) and keeps the separate `asr-env/` environment of section 18.2 for now. Sharing the backend's lockfile, as Dongle does, is possible later and is not decided.
- **Mac development and small deployments:** start everything in Docker except the transcription worker (`docker compose up --scale transcriber=0`) and run that worker natively. It needs to reach PostgreSQL, and in NT2W also Redis, on ports bound to 127.0.0.1.
- Dongle's whole backend runs on Python 3.14. It has not been run on Python 3.15.

**Measured in Dongle.** Single observations on Mandarin audio, not benchmarks:

| Setup | Speed | Memory at peak |
|---|---|---|
| Qwen3-ASR-0.6B + aligner, CPU PyTorch in Docker, 6 cores | about 35 s per minute of audio (about 1.7x real time); an 83-second clip took 45 s | about 10 GB |
| Qwen3-ASR-1.7B + aligner, same setup | slower | about 15 GB |
| MLX on an Apple Silicon Mac (default model 1.7B) | a 9-minute video in about 45 s (about 12x real time) | not recorded |

- In one test the 0.6B model's text on CPU matched the 1.7B model's text on MLX 99.9%. This is Mandarin only; repeat for English before choosing a size.
- The speech models are a download of about 3.5 GB.

### 19.11 Gaps in Dongle that NT2W must close

- The truncated flag is computed but neither stored nor shown. NT2W stores it (FR-09, AC-29).
- An alignment error fails the whole video and discards the recognised text. NT2W does the same (FR-09, ADR-0008); keeping each chunk's text so that alignment could be retried without repeating recognition is left until a failure is seen that a retry would fix.
- No rule limits segment length, and the sentence rules know only Chinese endings (section 19.7).
- No CUDA image; GPU speed and memory are unmeasured. NT2W builds one (ADR-0026), measured on one GPU, an RTX 3060: 14.5× to 19.7× real time with the download, 4,772 MiB of GPU memory for one transcription job (`docs/operations/benchmark.md`).
- No test on real English or mixed-language audio.
- Videos that failed keep their rows; nothing prunes them.
- Model names are recorded with a transcript, but not model revisions; NT2W pins and records revisions (section 18.4).

### 19.12 Tests to port

Dongle's pipeline tests run without models, YouTube or a database, using fake models and synthetic audio. Port them with the code, then add English and mixed-language cases.

- **Chunking:** short audio is one chunk; chunks never exceed the limit and cover the audio exactly; the cut falls in a pause before the limit; a pause between sentences is preferred to a gap between words; a pause long before the limit is not used; pure silence is cut as late as possible.
- **Decoding:** any WAV becomes 16 kHz mono float32; an unreadable file and a missing FFmpeg raise a transcription error.
- **Transcriber:** chunk timestamps are shifted by the chunk offset and kept inside the chunk; silent chunks are not aligned; progress after each chunk; truncation in any chunk is reported; models load on first use and are kept; empty audio loads no models; missing timestamps, mismatched timestamps and an aligner refusal raise a transcription error; the module imports without torch or numpy.
- **Sentences:** split at ending marks, not at commas; closing quote stays with its sentence and opening quote starts the next; punctuation kept in place between tokens; multi-character tokens; a symbol inside a token splits it and shares its time; symbols between tokens kept; an ending mark inside a token still ends the sentence; case-insensitive match; missing, extra and different tokens raise an alignment error.
- **Download:** playlist links download one video; refusals for live, too long, unknown length and labelled language; yt-dlp's reasons mapped to messages; an existing file is replaced; progress as fractions.

### 19.13 Where to find it in the Dongle repository

| Topic | File |
|---|---|
| Video ID parsing and canonical URL | `backend/src/dongle/youtube.py` |
| Download, checks before download, error classification | `backend/src/dongle/pipeline/download.py` |
| Decoding and splitting at quiet points | `backend/src/dongle/pipeline/transcribers/audio.py` |
| Recognition, alignment, chunk loop (PyTorch) | `backend/src/dongle/pipeline/transcribers/qwen_torch.py` |
| MLX backend | `backend/src/dongle/pipeline/transcribers/qwen_mlx.py` |
| Backend factory | `backend/src/dongle/pipeline/transcribers/__init__.py` |
| Text and token reconciliation, sentence grouping | `backend/src/dongle/pipeline/sentences.py` |
| Worker loop, heartbeat, progress, SIGTERM handling | `backend/src/dongle/worker/runner.py`, `heartbeat.py`, `progress.py`, `main.py` |
| Transcribe handler (job folder, idempotent start) | `backend/src/dongle/worker/handlers/transcribe.py` |
| Transcript storage | `backend/src/dongle/db/lesson_store.py`, `db/records/transcripts.py` |
| Image targets and dependency extras | `backend/Dockerfile`, `backend/pyproject.toml`, `docker-compose.yml` |
| Tests | `backend/tests/unit/pipeline/`, `backend/tests/unit/worker/` |

## 20. Revision history and unresolved approvals

- v0.5, revised 2026-12-14 (evidence, ADR-0026's note of that date): sections 16, 18.4, 19.4, 19.10 (the PyTorch row) and 19.11 record the CUDA build's first run on a GPU, an RTX 3060, with its speed and memory. No requirement changes.
- v0.5, revised 2026-12-13 (owner's decision, ADR-0029): section 12's security requirement names its one exception to TLS beyond localhost: a new install answers on a trusted local network over plain HTTP while `NT2W_LAN_ACCESS` is true, which `make install` sets; behind a reverse proxy with HTTPS it is false. No other requirement changes.
- v0.5, revised 2026-12-13 (owner's decision, UX-112): section 17.8 gains a sixth alert condition: while an account request waits for approval, administrators are told through their notification destinations, once and again after `NT2W_ALERT_REPEAT_HOURS` while it waits, with how many requests wait and a link to the Admin accounts page, never the asker's username or email. No other requirement changes.
- v0.5, revised 2026-12-13 (WI-039, the owner's plan of that date for UX-098): section 11 lists `POST /subscriptions/{id}/first-sync`, which starts a failed first sync again, and records that such a restart counts against the hourly follow limit; the limit's refusal of a resume, which this section already required, is now built.
- v0.5, revised 2026-12-12 (owner's decision, ADR-0003's amendment of that date): sections 16, 18.2 and 19.10 name the transcription environment's folder `asr-env/`, which was `asr/`: it holds an environment and no code, and the backend package `asr` holds the code. The Compose profile, the image stage and the backend package keep the name `asr`. No requirement changes.
- v0.5, revised 2026-12-11 (owner's decision, ADR-0028): section 16 records that the tested models are the defaults: the Qwen3-ASR-0.6B and forced-aligner revisions and `qwen3:4b-instruct`, with an empty summary model switching summaries off. Section 18's rule that model revisions are pinned is unchanged: a default commit is a pin.
- v0.5, revised 2026-12-11 (owner's decisions, OD-10, OD-16, OD-19, OD-20, OD-21 and OD-35): sections 2, 4, 6, 8, 10 and 17.7 record that the owner confirmed the rest of what was decided under delegation: date-only publication dates in sync windows (ADR-0011), the timed tokens kept with each segment, the search normalisation, search over titles and summaries, and the native notification adapters (ADR-0012). OD-35 (ADR-0008) needed no change to the text.
- v0.5, revised 2026-12-11 (owner's decisions, OD-06, OD-09, OD-13, OD-14, OD-15 and OD-22): sections 2, 4, 6, 7, 9, 16 and 17.4 record that the owner confirmed what was decided under delegation: the Shorts and livestream defaults, the scheduler of ADR-0015, the alignment-failure rule of ADR-0008, the language skip of ADR-0007 and the historical-notification setting of ADR-0018. FR-11 now says the summary is written in the language heard over the most audio, with no output-language setting.
- v0.5, revised 2026-12-11 (owner's decisions, OD-03, OD-12 and OD-24): section 16 records that the owner confirmed the SLOs of WI-034 and 0.6B as the speech model's default, and chose `qwen3:4b-instruct` as the default summary model (ADR-0027). No requirement changes.
- v0.5, revised 2026-12-11 (owner's decision, ADR-0026, OD-18): sections 16, 17.1, 19.10 and 19.11 record the CUDA build of the transcription image and `compose.nvidia.yaml` (WI-035), not yet run on a GPU. No requirement changes.
- v0.5, revised 2026-12-11 (ADR-0025, WI-034): section 2 and section 16 record that the host is the owner's Mac for now (OD-01); section 16 records the provisional SLOs, set from the benchmark there under the owner's delegation and to be confirmed (OD-24); section 17.9 adds the speeds measured there. No requirement changes.
- v0.5, revised 2026-12-10 (owner's decision, OD-24): sections 11 and 16 record the hourly follow limit, `NT2W_FOLLOWS_PER_HOUR` (20 by default), answered `429 too_many_follows` after the channel quota. Built on the branch `fix-follow-limit`.
- v0.5, revised 2026-12-10 (owner's decision): the owner confirmed ADR-0022; NT2W is AGPL-3.0-only (section 16). No requirement changes.
- v0.5, revised 2026-12-10 (WI-017 follow-up, under the owner's delegation, to be confirmed): FR-11 says that a video whose completed transcript has no segments, because no speech was heard, gets no summary and no notification and is not a failure; its pages say that no speech was found. Found in the owner's stack, where such a video's summary job failed. No other requirement changes.
- v0.5, revised 2026-12-10 (UX-082 to UX-090): section 11 gives the channels no one follows their own Admin page, and the Admin jobs page names each failed job's video, also for a channel the administrator does not follow (an operations exception to FR-02's visibility rule, owner to confirm). No other requirement changes.
- v0.5, revised 2026-12-10 (WI-031): section 18.5 points to the setup guide, the generated version manifest, the third-party notices and the licence review. No requirement changes.
- v0.5, revised 2026-12-10 (correction against the code): section 10's `audit_events` names its JSON column `details`, as built, not `metadata`; `channels` has no `url` column, since a channel's address is built from its YouTube ID. No requirement changes.
- v0.5, revised 2026-12-10 (WI-025 to WI-029): Records M6's operations, backups, retention and limits as built. Section 10 gains the operational tables `heartbeats`, `alerts` and `backup_runs`, `processing_jobs.last_error_class`, `channels.last_followed_at` and the `channel_purged` audit action. Section 11 gains the Admin jobs page, the purge on the Admin page, the routes `/admin/jobs`, `/admin/unreferenced-channels` and `/metrics`, and the `409 channel_limit_reached` and `429 too_many_requests` answers. Section 17.1 adds the `backup` container (ADR-0023); section 17.2 the per-client limits and `NT2W_TRUSTED_PROXY_HOPS`; section 17.7 that the scheduler holds the notification key for alerts (ADR-0021); section 17.8 the log rotation, the metrics, the five alert conditions and their settings, the backups and the retention as built; sections 18.1 and 18.5 point to what was built and to `docs/operations/backup-and-restore.md`. ADR-0024 (under the owner's delegation, to be confirmed) refines ADR-0020: the channel quota answers `409`, search is counted per account, and sign-in and registration are counted per client only behind a declared proxy (sections 11, 16 and 17.2). WI-025 and WI-028 needed no edit. No requirement changes.
- v0.5, revised 2026-12-09 (owner's decisions): OD-23 decided (ADR-0019): shared content is kept until an administrator purges an unreferenced channel. OD-24 decided in part (ADR-0020): quotas and rate limits are settings; SLOs wait for the deployment host. Alerts are checked in the application and sent to administrators' destinations (ADR-0021, section 17.8). OD-25 decided under the owner's delegation (ADR-0022): NT2W is AGPL-3.0-only (section 16). No requirement changes.
- v0.5, revised 2026-12-09 (owner's decision): The product is renamed from N2Watch to NT2W. The name changes wherever it appeared: this document and its file name, the Python package (`nt2w`), the prefix of every setting (`NT2W_`), the Compose project, the images and the pages. No requirement, criterion, decision or section number changes, and nothing the product must do changes.
- v0.5, revised 2026-12-08 (WI-017): ADR-0013 (under the owner's delegation): stream trimming in section 17.3 may drop a message not yet acknowledged, since the outbox publishes it again; it must never lose work. Section 10's `processing_jobs` gains `postponed_since`, from which a postponed job's wait is counted. No requirement changes.
- v0.5, revised 2026-12-08 (WI-022): OD-22 decided under the owner's delegation (ADR-0018): historical means published before the user's first sync window; initial notifications on and historical off by default, as operator settings (FR-16, section 17.7). A notification is one plain-text message per video and destination, shortened to fit rather than split (section 17.7). Section 10's `notification_deliveries` gains its job, kind, timestamps and statuses.
- v0.5, revised 2026-12-08 (WI-021): Users choose their own time zone and playback lead-in on the Settings page. Section 2's time zone row, FR-13's proposed lead-in (now 0 to 30 seconds, default 3), section 10's `users` (a null `timezone` means the operator's default; the preferences are a `lead_in_seconds` column) and section 11's routes (`/preferences`; `/me` gives the time zone) record what was built under the owner's delegation. No requirement changes.

- v0.5, revised 2026-12-08 (WI-019): OD-06 decided under the owner's delegation (ADR-0015): the scheduler is a tick under a PostgreSQL advisory lock, not APScheduler (sections 2, 16, 17.1, 17.4 and 18). Section 10's `schedules` holds check times or an interval, one row per user; a new `sync_requests` groups the runs of one initial sync, scheduled check or manual request, and `sync_history` gains the request, its job and the shortened-window flag. Section 11's illustrative routes become `/schedule` and `/sync-requests`, as built; the manual request names one subscription or none (all), as FR-06 says, and carries no notification switch until notifications are built. A schedule holds several daily times or one interval, which FR-05's "one or more check times or intervals" allows. No requirement changes.
- v0.5, revised 2026-12-08 (WI-016): OD-21 decided under the owner's delegation (ADR-0012): notifications are sent through native HTTPS adapters on httpx, not Apprise (sections 2, 17.7 and 18). Section 10's `notification_settings` becomes `notification_destinations`, with a name, a credential hint and a creation time, as built. No requirement changes.
- v0.5, revised 2026-12-08 (WI-014): OD-14 decided under the owner's delegation: an alignment failure fails the transcription at once with no text-only transcript (FR-09). OD-35 decided by the coordinating session under the owner's delegation: the download runs inside the transcription job (sections 17.3 and 18.3). The ASR model size is a setting with 0.6B as its default until the benchmark (section 16). All three in ADR-0008; sections 17.5, 19.5 and 19.11 now say the same as FR-09. No requirement changes beyond settling FR-09's TBD.
- v0.5, revised 2026-12-08 (WI-011): OD-15 decided under the owner's delegation (ADR-0007; section 16). Section 19.8 records NT2W's own FFmpeg conversion to 16 kHz mono WAV, the overall download deadline, a folder per attempt inside the job's folder and the yt-dlp wordings for rate limits and upcoming streams; section 19.9 records that NT2W keeps no audio for debugging and sweeps abandoned folders. No requirement changes.
- v0.5, revised 2026-12-08 (WI-008): The data model's `outbox_events` holds one row per job (job ID, available and published times) instead of a separate event key, payload and status, and `processing_jobs` lists the fencing token and the heartbeat, finish and creation times the queue gate uses (section 10; ADR-0005, which also settles the retry, backoff, lease and redelivery numbers of OD-11). The queue stack of section 17.3 passed its reliability gate and OD-05 is confirmed under the owner's delegation. No requirement changes.
- v0.5, revised 2026-12-08 (WI-003): API paths carry no version segment; the `/api/v1/` paths in section 11 are illustrative. No requirement changes.
- v0.5, revised 2026-12-07 (WI-001): The Next.js application's folder is `frontend/`, not `web/` (owner's decision, ADR-0003; section 18.2). The pnpm pin is corrected to 12.26.0, the registry's latest; 12.27.0 does not exist (sections 18 and 18.2). No requirement changes.
- v0.5, revised 2026-12-07 (owner decisions): ASR loading route decided as transformers-native (ADR-0001; sections 16, 18.1, 18.4, 19.10). API conventions decided (ADR-0002; section 11). Add the Maintainability and Interface requirements to section 12, the NT2W link in notifications to FR-16, and AC-32 and AC-33. Section 16 notes the proposed defaults the owner confirmed. The technology stack is unchanged.
- v0.5, revised 2026-12-07: Add section 19, lessons from the Dongle reference implementation for download, chunking, recognition, forced alignment, segment building and transcription workers. Update FR-07, FR-09, FR-10, the data model, sections 16, 17.5, 17.9 and 18, and add AC-25 to AC-31. The technology stack is unchanged. New open decision: ASR loading route (`qwen-asr` package or transformers-native).
- v0.5: Preserve all v0.4 product requirements, switch broker preference to Redis Open Source 8, add uv/fnm/pnpm setup, dated release baseline, separate ASR runtime and production pinning/security gates, and modern yt-dlp runtime dependencies.
- Owner requested latest stable and supported dependencies. Latest compatible stable is the release gate; Python 3.12 for Qwen is a deliberate compatibility exception, not an outdated recommendation. PostgreSQL 19 is a proposed candidate, with 18.7 fallback.
- Taskiq, APScheduler and Apprise remain recommended pending integration testing; exact ASR hardware/model size, Ollama model, retention policy, project licence, deployment host and performance targets remain open. No live install, GPU test or complete dependency/security/licence audit was performed.
