-- Made-up content for the restart phase of scripts/stack-test.sh (WI-025, AC-21):
-- a channel the stack-test account follows, a video with its transcript and
-- summary, and a video whose processing job waits. It is seeded because the
-- test must not reach YouTube, so discovery cannot find any. It is loaded after
-- the stack-test account exists, since the subscription names that account.
-- Nothing here is real: the channel, videos and text are invented.

BEGIN;

INSERT INTO channels (id, youtube_channel_id, name) VALUES
  ('00000000-0000-4000-8000-0000000025c1', 'UCstacktestchannel000000', 'Example Restart Channel');

INSERT INTO subscriptions (id, user_id, channel_id, initial_sync_completed_at)
SELECT gen_random_uuid(), id, '00000000-0000-4000-8000-0000000025c1', now()
FROM users WHERE username = 'stack-test';

INSERT INTO videos (
  id, youtube_video_id, channel_id, title, youtube_url, published_at,
  publication_date, publication_precision, duration_seconds, language,
  transcript_status, transcript_truncated, asr_model, aligner_model
) VALUES
  ('00000000-0000-4000-8000-0000000025a1', 'stReady0001', '00000000-0000-4000-8000-0000000025c1',
   'A video that is transcribed and summarised', 'https://www.youtube.com/watch?v=stReady0001',
   now() - interval '2 hours', (now() - interval '2 hours')::date, 'exact', 60, 'en',
   'pending', false, NULL, NULL),
  ('00000000-0000-4000-8000-0000000025a2', 'stQueued001', '00000000-0000-4000-8000-0000000025c1',
   'A video still waiting for its transcript', 'https://www.youtube.com/watch?v=stQueued001',
   now() - interval '1 hour', (now() - interval '1 hour')::date, 'exact', 60, NULL,
   'pending', false, NULL, NULL);

INSERT INTO transcript_segments (video_id, segment_index, start_ms, end_ms, text, tokens) VALUES
  ('00000000-0000-4000-8000-0000000025a1', 0, 1200, 4800, 'The harbour opens at dawn.', '[]'),
  ('00000000-0000-4000-8000-0000000025a1', 1, 5100, 9300, 'Ships wait for the tide.', '[]');

UPDATE videos SET
  full_transcript = (SELECT string_agg(text, ' ' ORDER BY segment_index) FROM transcript_segments WHERE video_id = videos.id),
  transcript_status = 'complete', asr_model = 'example-asr', aligner_model = 'example-aligner'
WHERE youtube_video_id = 'stReady0001';

INSERT INTO summaries (id, video_id, language, configuration_key, summary_text) VALUES
  (gen_random_uuid(), '00000000-0000-4000-8000-0000000025a1', 'en', 'example',
   'The harbour opens at dawn, and ships wait for the tide.');

-- The waiting video's processing job; no worker in the test stack runs this
-- stage. The stack test reads it back by this ID.
INSERT INTO processing_jobs (id, job_key, stage, status, video_id, attempts, fencing_token)
VALUES ('00000000-0000-4000-8000-0000000025b0', 'process_video:00000000-0000-4000-8000-0000000025a2', 'process_video', 'queued',
        '00000000-0000-4000-8000-0000000025a2', 0, 0);
-- Its message, as enqueue_job writes it: the dispatcher publishes it to a
-- stream that nothing reads here, where it waits across the restarts.
INSERT INTO outbox_events (job_id) VALUES ('00000000-0000-4000-8000-0000000025b0');

COMMIT;
