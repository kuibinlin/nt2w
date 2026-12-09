-- Made-up shared content for the browser tests of the Feed, Videos, Video
-- details (WI-018) and Search (WI-020) pages. scripts/browser-test.sh loads it into its throwaway
-- stack after making the browser-test account, since discovery cannot reach
-- YouTube there. Nothing here is real: channels, videos and text are invented.
--
-- browser-test follows "Example Science Weekly" and not "A Channel Nobody Here
-- Follows", whose video e2eHidden01 must look like one that does not exist.

BEGIN;

INSERT INTO channels (id, youtube_channel_id, name) VALUES
  ('00000000-0000-4000-8000-0000000000c1', 'UCe2efollowedchannel0000', 'Example Science Weekly'),
  ('00000000-0000-4000-8000-0000000000c2', 'UCe2eunfollowedchannel00', 'A Channel Nobody Here Follows');

INSERT INTO subscriptions (id, user_id, channel_id, initial_sync_completed_at)
SELECT gen_random_uuid(), id, '00000000-0000-4000-8000-0000000000c1', now()
FROM users WHERE username = 'browser-test';

INSERT INTO videos (
  id, youtube_video_id, channel_id, title, youtube_url, published_at,
  publication_date, publication_precision, duration_seconds, language,
  transcript_status, transcript_truncated, asr_model, aligner_model
) VALUES
  ('00000000-0000-4000-8000-0000000000a1', 'e2eEnglish1', '00000000-0000-4000-8000-0000000000c1',
   'How ports in Southeast Asia are adopting automation', 'https://www.youtube.com/watch?v=e2eEnglish1',
   now() - interval '2 hours', (now() - interval '2 hours')::date, 'exact', 2520, 'en',
   'pending', false, NULL, NULL),
  ('00000000-0000-4000-8000-0000000000a2', 'e2eChinese1', '00000000-0000-4000-8000-0000000000c1',
   '新加坡的人工智能投资', 'https://www.youtube.com/watch?v=e2eChinese1',
   now() - interval '5 hours', (now() - interval '5 hours')::date, 'exact', 900, 'zh',
   'pending', false, NULL, NULL),
  ('00000000-0000-4000-8000-0000000000a3', 'e2eQueued01', '00000000-0000-4000-8000-0000000000c1',
   'A video still waiting for its transcript', 'https://www.youtube.com/watch?v=e2eQueued01',
   now() - interval '1 hour', (now() - interval '1 hour')::date, 'exact', 600, NULL,
   'pending', false, NULL, NULL),
  ('00000000-0000-4000-8000-0000000000a5', 'e2eMarkup01', '00000000-0000-4000-8000-0000000000c1',
   'Why <b>bold</b> claims about ports & <script>alert("title")</script> fail', 'https://www.youtube.com/watch?v=e2eMarkup01',
   now() - interval '30 hours', (now() - interval '30 hours')::date, 'exact', 300, 'en',
   'pending', false, NULL, NULL),
  ('00000000-0000-4000-8000-0000000000a4', 'e2eHidden01', '00000000-0000-4000-8000-0000000000c2',
   'A video of a channel nobody here follows', 'https://www.youtube.com/watch?v=e2eHidden01',
   now() - interval '3 hours', (now() - interval '3 hours')::date, 'exact', 600, 'en',
   'pending', false, NULL, NULL);

-- Forty English segments, so that the transcript is long enough to scroll.
INSERT INTO transcript_segments (video_id, segment_index, start_ms, end_ms, text, tokens)
SELECT '00000000-0000-4000-8000-0000000000a1', n, n * 6000 + 2400, n * 6000 + 7800,
  format('Point %s: ports in the region are testing automated cranes and shared data systems.', n + 1),
  '[]'
FROM generate_series(0, 39) AS n;

INSERT INTO transcript_segments (video_id, segment_index, start_ms, end_ms, text, tokens) VALUES
  ('00000000-0000-4000-8000-0000000000a2', 0, 2000, 5000, '新加坡在过去十年大力投资人工智能。', '[]'),
  ('00000000-0000-4000-8000-0000000000a2', 1, 5000, 9000, '很多公司正在把现有的模型用在医院、港口和学校里。', '[]');
-- Text that looks like markup, which every page must show as text (WI-020 C4).
INSERT INTO transcript_segments (video_id, segment_index, start_ms, end_ms, text, tokens) VALUES
  ('00000000-0000-4000-8000-0000000000a5', 0, 4000, 9000, 'Some say <img src=x onerror=alert("segment")> is how ports talk.', '[]');
INSERT INTO transcript_segments (video_id, segment_index, start_ms, end_ms, text, tokens)
SELECT '00000000-0000-4000-8000-0000000000a4', 0, 1000, 4000, 'This sentence must never be shown to browser-test.', '[]';

-- The readable text is the segments joined as transcript storage joins them:
-- a space between English sentences, none between Chinese ones.
UPDATE videos SET
  full_transcript = (SELECT string_agg(text, ' ' ORDER BY segment_index) FROM transcript_segments WHERE video_id = videos.id),
  transcript_status = 'complete', asr_model = 'example-asr', aligner_model = 'example-aligner'
WHERE youtube_video_id IN ('e2eEnglish1', 'e2eMarkup01', 'e2eHidden01');
UPDATE videos SET
  full_transcript = (SELECT string_agg(text, '' ORDER BY segment_index) FROM transcript_segments WHERE video_id = videos.id),
  transcript_status = 'complete', asr_model = 'example-asr', aligner_model = 'example-aligner'
WHERE youtube_video_id = 'e2eChinese1';

INSERT INTO summaries (id, video_id, language, configuration_key, summary_text) VALUES
  (gen_random_uuid(), '00000000-0000-4000-8000-0000000000a1', 'en', 'example',
   E'Overview\nPorts across Southeast Asia are trying automated cranes and shared data systems, and the speakers weigh what that means for jobs.\n\nKey takeaways:\n- Singapore and Port Klang lead the trials.\n- Unions ask for retraining before machines arrive.'),
  (gen_random_uuid(), '00000000-0000-4000-8000-0000000000a2', 'zh', 'example',
   E'概述：新加坡在人工智能上投入很多，演讲者认为进步来自把现有模型用在实际工作中。'),
  (gen_random_uuid(), '00000000-0000-4000-8000-0000000000a4', 'en', 'example',
   'This summary must never be shown to browser-test.');

-- The queued video's processing job; no worker in the test stack runs this stage.
INSERT INTO processing_jobs (id, job_key, stage, status, video_id, attempts, fencing_token)
VALUES (gen_random_uuid(), 'process_video:00000000-0000-4000-8000-0000000000a3', 'process_video', 'queued',
        '00000000-0000-4000-8000-0000000000a3', 0, 0);

-- One channel no one follows for each browser-test project to purge from the
-- Admin page (WI-029), each with a video, a transcript and a summary.
INSERT INTO channels (id, youtube_channel_id, name, last_followed_at)
SELECT gen_random_uuid(), format('UCe2epurge%s', lpad(n::text, 14, '0')),
       format('Old Channel (%s)', project), now() - interval '40 days'
FROM unnest(ARRAY['phone', 'desktop', 'desktop with scroll bars']) WITH ORDINALITY AS p(project, n);
INSERT INTO videos (
  id, youtube_video_id, channel_id, title, youtube_url, published_at,
  publication_date, publication_precision, duration_seconds, language,
  transcript_status, transcript_truncated, full_transcript, asr_model, aligner_model
)
SELECT gen_random_uuid(), format('e2ePurge%s', right(youtube_channel_id, 3)), id,
       'A video of a channel no one follows', format('https://www.youtube.com/watch?v=e2ePurge%s', right(youtube_channel_id, 3)),
       now() - interval '60 days', (now() - interval '60 days')::date, 'exact', 600, 'en',
       'complete', false, 'A sentence to purge.', 'example-asr', 'example-aligner'
FROM channels WHERE youtube_channel_id LIKE 'UCe2epurge%';
INSERT INTO transcript_segments (video_id, segment_index, start_ms, end_ms, text, tokens)
SELECT videos.id, 0, 1000, 4000, 'A sentence to purge.', '[]'
FROM videos JOIN channels ON channels.id = videos.channel_id
WHERE channels.youtube_channel_id LIKE 'UCe2epurge%';
INSERT INTO summaries (id, video_id, language, configuration_key, summary_text)
SELECT gen_random_uuid(), videos.id, 'en', 'example', 'A summary to purge.'
FROM videos JOIN channels ON channels.id = videos.channel_id
WHERE channels.youtube_channel_id LIKE 'UCe2epurge%';

COMMIT;
