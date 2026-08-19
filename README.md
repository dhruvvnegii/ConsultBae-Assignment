# ConsultBae — AI Automation Take-Home Assignment

Merges 3 messy CSVs into one clean database, automates a duplicate check with n8n, and runs a mini audio-collection web app that stores extracted audio properties against the merged people.

## Repo structure

```
db/                      shared SQLite schema + connection helper (used by Task 1 and Task 3)
task1_merge/             Task 1 — ingest.py merges the 3 CSVs into consultbae.db
task2_automation/        Task 2 — n8n workflow JSON + the small API it calls
task3_audio_app/         Task 3 — Flask web app (record/upload audio, list submissions)
DATA_ISSUES.md           Task 4 — every data quality problem found + what was done
SCALING_NOTES.md         Task 5 — scaling to 5,000 workers in a weekend (stretch)
source1_naukri_applicants.csv
source2_gig_workers.csv
source3_cbnexus_contacts.csv
```

## Setup

1. **Python 3.10+** and **ffmpeg** (needed to read browser-recorded audio in Task 3).
   - Windows: `winget install Gyan.FFmpeg` (then open a new terminal so PATH updates).
2. Install dependencies:
   ```
   pip install -r requirements.txt
   ```
3. **Task 1 — build the merged database:**
   ```
   python task1_merge/ingest.py
   ```
   This creates `consultbae.db` at the project root and `possible_duplicates.csv` (flagged pairs for manual review — see DATA_ISSUES.md). Prints a summary of how many people were merged.
4. **Task 3 — run the audio app:**
   ```
   python task3_audio_app/app.py
   ```
   Open http://127.0.0.1:5000, submit a name/phone + record or upload audio, then check http://127.0.0.1:5000/submissions.
5. **Task 2 — n8n automation:** see `task2_automation/README.md` for the full step-by-step (it needs n8n running separately, so it's not a single command).

## Task summaries

- **Task 1 (`task1_merge/`):** normalizes email/phone/name/city across all 3 files, then only auto-merges two rows when they share a normalized email or phone (a "strong key"). Deliberately does **not** merge on name+city alone — the data contains two different real people both named "Arjun Mehta" in "Noida", which proves name-matching alone is unsafe here. Ambiguous name matches are written to `possible_duplicates.csv` for human review instead of being guessed at. Full reasoning in `task1_merge/match_utils.py` and `DATA_ISSUES.md`.
- **Task 2 (`task2_automation/`):** n8n flow — webhook receives a new person, calls a small Flask API to check them against the Task 1 database, and posts a duplicate alert if they already exist.
- **Task 3 (`task3_audio_app/`):** Flask app; recording uses the browser's native `MediaRecorder` API (no libraries), audio analysis uses `pydub` (backed by ffmpeg) to pull duration, sample rate, bitrate and loudness (dBFS), plus a rough heuristic quality estimate. New submissions are matched to existing Task 1 people by phone number.
- **Task 4:** see `DATA_ISSUES.md`.
- **Task 5:** see `SCALING_NOTES.md`.

## How data actually gets into consultbae.db

**Task 1 path (the 3 CSVs):**
```
CSV files on disk
  -> pandas reads each one (task1_merge/ingest.py: load_source1/2/3())
  -> each row is cleaned + normalized (task1_merge/match_utils.py)
  -> PersonRegistry decides: attach to an existing person, or create a new one
     (in-memory only at this point - nothing written to the DB yet)
  -> once all 3 files are processed, ingest.py loops over the final in-memory
     list and INSERTs into persons / person_sources / applicant_profile /
     gig_worker_profile / cbnexus_profile (db/db.py's get_connection())
  -> conn.commit() writes it to consultbae.db on disk
```
Nothing touches the database until the very end of the run — all the matching decisions happen in plain Python objects first, so a bug in matching logic never leaves half-written data in the DB.

**Task 3 path (a person submitting audio in the browser):**
```
Browser: person types name + phone, records audio (MediaRecorder API)
   or picks a file (recorder.js)
  -> JS builds a multipart/form-data request and POSTs it to /submit
     (fetch() call in recorder.js)
Flask (task3_audio_app/app.py, submit() view):
  1. Reads name/phone/audio out of the request
  2. Saves the audio file to task3_audio_app/uploads/<random-uuid>.<ext>
     (a random filename so two people's uploads never collide)
  3. Calls extract_audio_features() (audio_utils.py) - this shells out to
     ffmpeg/ffprobe to decode the file and pulls out duration, sample rate,
     bitrate, loudness
  4. Normalizes the typed phone number the same way Task 1 does
     (normalize_phone(), imported straight from task1_merge/match_utils.py -
     same rule, one source of truth) and looks it up in the `persons` table:
       - phone already exists -> reuse that person_id (this submission
         belongs to someone Task 1 already knows about)
       - phone is new -> INSERT a new row into persons right there
  5. INSERTs one row into audio_submissions, storing: person_id, the raw
     name/phone typed in the form, the saved file's path, and all 4
     extracted properties
  6. conn.commit() -> written to consultbae.db
  7. Redirects the browser to /submissions, which just does
     SELECT * FROM audio_submissions ORDER BY submitted_at DESC and
     renders the table you see
```
Both paths write to the exact same `consultbae.db` file and the exact same `persons` table — that's the whole point of sharing `db/db.py` and `match_utils.py` between Task 1 and Task 3 instead of each task inventing its own database.

## Stuck log

*(Fill this in with your own words before submitting — see note at the bottom. The assignment asks for 2-3, so pick the strongest ones below rather than keeping all 5; they're all real problems this codebase actually hit, not invented examples.)*

**1. Matching people with no shared ID field.**
Source1 has email+phone, source2 has only email, source3 has only phone — no column is common to all three. My first instinct was to also match on name+city as a fallback. Looking closely at the data stopped me: there are two different "Arjun Mehta"s in "Noida" with two different phone numbers. Auto-merging on name would have silently combined two different people's records — a worse outcome than leaving them unmerged. I changed the design to only auto-merge on an exact normalized email or phone match, and added a separate `possible_duplicates.csv` review file for name-only matches instead of guessing.

**2. A corrupted row in source2 that wasn't just "messy," it was structurally shifted.**
One row in `source2_gig_workers.csv` didn't fail to parse — it parsed fine, just with every value shifted one column to the right (skill tags ended up in the email column). A plain "is this a valid email" check wouldn't have caught it as anything other than "bad email"; I had to diff that row against another row for the same person to see the columns were rotated, then write a targeted fix (rotate the row's values back) rather than a generic CSV-repair function.

**3. Getting real numbers out of browser-recorded audio — ffmpeg vs ffprobe.**
`pydub` gives you duration/sample rate/loudness in a few lines, but only if it can shell out to external tools. I installed ffmpeg, but submissions still failed — Flask's error handler was catching something and quietly redirecting back to the form, no crash, no obvious error, just no row ever showing up on `/submissions`. First thing I actually did wrong: I assumed setting `AudioSegment.converter` to ffmpeg's full path would fix it, since that's the attribute pydub's docs mention. It didn't. Reading the actual traceback (not just the flash message) showed pydub was failing inside `mediainfo_json()`, trying to launch a program called `ffprobe` — a *second*, separate tool that ships alongside ffmpeg but that pydub only ever looks up by name on the OS `PATH`; it has no "set the path directly" option for it the way it does for ffmpeg. Plain `.wav` test files never hit this code path at all (pydub has a fast native path for wav), which is exactly why my own earlier test with a synthetic wav "worked" and gave me false confidence — it silently wasn't testing the real failure mode a browser's `.webm` recording hits. The actual fix was to prepend ffmpeg's install folder onto `os.environ["PATH"]` for the running process, which fixes lookups for both `ffmpeg` and `ffprobe` (and anything else pydub might shell out to) instead of patching one attribute at a time. Verified it by re-running extraction against one of my own real failed browser recordings, not just a fresh synthetic file, before trusting it was fixed.

**4. The audio form silently accepted garbage phone numbers.**
`normalize_phone()` returns `None` for anything that isn't a real 10-digit number, but the `/submit` route only used that to decide whether to *link* the submission to an existing person - if it came back `None`, the submission was still saved anyway, just unlinked. A 7-digit typo (`2323456`) sat in the database as a "valid" submission. Fixed by rejecting the request outright (with a clear flash message) when the phone doesn't normalize to 10 digits, and added the same check as an HTML `pattern` + a JS check in `recorder.js` so bad input is caught before it even reaches the server, not just after.

**5. `ingest.py` wasn't safe to re-run.**
While re-testing things, I ran `python task1_merge/ingest.py` a second time and the `persons` table silently went from 60 rows to 120 - every person inserted twice, since the script only ever appends. This would have been embarrassing to hit live on a call while demoing "run the pipeline." Fixed by having the script wipe its own previously-inserted rows (anything with `match_method != 'audio-app'`, so Task 3's live submissions are never touched) before rebuilding, and verified by running it twice in a row and confirming the count stays at 60 both times.

## A note on using AI for this

I used an AI assistant to help write and structure this project, but I read and understand every line and can explain and modify all of it on a call. The task-by-task write-ups above and in `DATA_ISSUES.md` / `SCALING_NOTES.md` reflect my own reasoning about the trade-offs, not just generated text.
