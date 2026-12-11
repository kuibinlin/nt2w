-- How long each video took through the pipeline on this host, from the jobs
-- table: the benchmark of WI-034 (docs/operations/benchmark.md). Read-only;
-- prints no title, transcript or account. Seconds throughout.
--
-- One row per transcription job: a video's newest summary job and its first
-- summary. A retried job's times are those of its last attempt.
--
--   waited           queued until a transcription worker claimed it
--   transcribed      claimed until done: the download and the transcription
--   speed            the audio's length over `transcribed` (× real time)
--   summarised       the summary job's claim until done
--   found_to_summary the video found until its summary was stored
SELECT
    to_char(transcription.created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD HH24:MI') AS queued_utc,
    coalesce(video.language, '-') AS language,
    split_part(video.asr_model, '@', 1) AS model,
    video.duration_seconds AS audio,
    transcription.status,
    transcription.attempts,
    round(extract(EPOCH FROM transcription.claimed_at - transcription.created_at)) AS waited,
    round(extract(EPOCH FROM transcription.finished_at - transcription.claimed_at)) AS transcribed,
    round(
        video.duration_seconds
        / nullif(extract(EPOCH FROM transcription.finished_at - transcription.claimed_at), 0),
        1
    ) AS speed,
    summary_job.status AS summary_status,
    round(extract(EPOCH FROM summary_job.finished_at - summary_job.claimed_at)) AS summarised,
    round(extract(EPOCH FROM summary.created_at - video.created_at)) AS found_to_summary
FROM processing_jobs AS transcription
JOIN videos AS video ON video.id = transcription.video_id
LEFT JOIN LATERAL (
    SELECT status, claimed_at, finished_at
    FROM processing_jobs
    WHERE video_id = video.id AND stage = 'summarise_video'
    ORDER BY created_at DESC
    LIMIT 1
) AS summary_job ON true
LEFT JOIN LATERAL (
    SELECT created_at FROM summaries WHERE video_id = video.id ORDER BY created_at LIMIT 1
) AS summary ON true
WHERE transcription.stage = 'process_video'
ORDER BY transcription.created_at;
