# Task 5 (stretch) — scaling the audio app to 5,000 gig workers over one weekend

No code here, just the honest engineering answer: what breaks first, and what I'd change before that launch.

## What breaks first

1. **SQLite write-locking.** SQLite allows only one writer at a time for the whole database file. With thousands of workers submitting around the same time (e.g. right after a "submit now" push notification goes out), concurrent `INSERT`s into `audio_submissions` will start queuing and timing out. This is the very first thing to fail, likely within the first hour of a real push.
2. **Local disk storage for audio files.** The app currently saves files to a folder on the same server (`task3_audio_app/uploads/`). At 5,000 submissions, even short clips (say 500KB–2MB each) is 2.5–10GB — fine for disk space on most hosts, but the real problem is: if the free-tier host (Render/Railway) restarts or redeploys the container, that local disk can be wiped, and every audio file is gone. Also, one server can't scale uploads horizontally if that data only lives on its own disk.
3. **Synchronous audio processing on the request thread.** `extract_audio_features()` runs pydub/ffmpeg decoding *during* the HTTP request. On slower phones/networks, or if many uploads land in the same few minutes, requests will start timing out mid-upload — the worker submitted, but never gets a "success" response, and may retry and submit twice.
4. **Duplicate/retry submissions.** Flaky mobile networks are guaranteed at this scale. If a worker's "Submit" times out and they tap it again, today's app has no idempotency check — it will happily create two `audio_submissions` rows (and possibly two "new person" records if their phone number was mistyped slightly differently the second time).
5. **No phone number validation.** A worker fat-fingering their phone number currently just creates a brand-new, unlinkable person record. At 5,000 submissions that's a meaningful chunk of unmatched/unpayable records.

## What I'd change before launch

- **Database:** move from SQLite to a real server database (Postgres) that handles concurrent writes properly. This is a one-line connection-string change in `db.py` given the schema is already plain SQL, not SQLite-specific tricks.
- **Storage:** upload audio directly to object storage (S3 / Cloudflare R2 / Backblaze B2) instead of local disk — durable, doesn't disappear on redeploy, and scales storage independently of the web server. The Flask route would just store the object key/URL in `audio_submissions.file_path`.
- **Processing:** make audio analysis asynchronous. The `/submit` request should only save the raw file and return "received" immediately; a background worker (Celery/RQ + Redis, or even a simple queue table polled by a cron job) does the ffmpeg extraction afterward and updates the row. This keeps the user-facing request fast and avoids timeouts.
- **Idempotency:** have the client generate a random submission ID (UUID) before upload and send it along; the server ignores a second request with an ID it's already seen. Cheap to add, removes the double-submit problem entirely.
- **Validation + rate limiting:** validate phone number format client- and server-side (e.g. exactly 10 digits after stripping country code), and rate-limit submissions per phone number/IP to blunt accidental retry storms or abuse.
- **Failure visibility:** log failed extractions (corrupt file, unsupported codec, ffmpeg crash) to a dead-letter table instead of just showing the user an error and losing the file — someone should be able to see "12 submissions failed processing" and retry them in bulk rather than each worker being told to "try again" individually.
- **Cost:** object storage + a small always-on worker dyno is cheap at this scale (a few dollars), but if this were to run every weekend indefinitely, I'd also add a lifecycle rule to move audio older than N days to cold/cheaper storage, since raw voice clips are rarely re-listened to after review.

## Bottom line

The current app is correctly scoped as a "mini" version for a take-home: one server, one file, synchronous processing. The single biggest structural change for 5,000 concurrent users isn't any one clever fix — it's moving from "everything happens on one request, on one disk, in one SQLite file" to "accept fast, store durably, process in the background."
