-- ConsultBae assignment - unified database schema
-- One person can appear in 1, 2 or all 3 source files. We store ONE row per
-- real human in `persons`, and keep the original per-source data in separate
-- "profile" tables so we never lose information while merging.

PRAGMA foreign_keys = ON;

-- One row per real, de-duplicated human being.
CREATE TABLE IF NOT EXISTS persons (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name       TEXT NOT NULL,          -- best/most complete name we saw
    email           TEXT,                   -- normalized lowercase email (nullable, source3 has none)
    phone           TEXT,                   -- normalized last-10-digit phone (nullable, source2 has none)
    city            TEXT,                   -- normalized city name
    match_method    TEXT NOT NULL,          -- how this identity was decided: 'email' | 'phone' | 'name+city' | 'single-source'
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Keeps a trace of every raw source row that fed into a person, so nothing
-- is silently thrown away and the merge is auditable.
CREATE TABLE IF NOT EXISTS person_sources (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id       INTEGER NOT NULL REFERENCES persons(id),
    source_file     TEXT NOT NULL,          -- e.g. 'source1_naukri_applicants.csv'
    raw_name        TEXT,
    raw_email       TEXT,
    raw_phone       TEXT,
    raw_city        TEXT,
    raw_row_json    TEXT                    -- full original row as JSON, for audit
);

-- Fields specific to source1 (naukri applicants)
CREATE TABLE IF NOT EXISTS applicant_profile (
    person_id           INTEGER PRIMARY KEY REFERENCES persons(id),
    experience_years    REAL,
    current_ctc         REAL,
    applied_date        TEXT,               -- stored normalized as YYYY-MM-DD
    skills               TEXT               -- comma separated, normalized casing
);

-- Fields specific to source2 (gig workers)
CREATE TABLE IF NOT EXISTS gig_worker_profile (
    person_id           INTEGER PRIMARY KEY REFERENCES persons(id),
    rate_raw            TEXT,               -- original value e.g. "1415/hr" or "15k/month"
    rate_per_hour_inr   REAL,               -- normalized to INR/hour where possible (monthly / 160 hrs)
    status               TEXT,              -- normalized: active | inactive | paused
    skill_tags           TEXT
);

-- Fields specific to source3 (CBNexus contacts)
CREATE TABLE IF NOT EXISTS cbnexus_profile (
    person_id            INTEGER PRIMARY KEY REFERENCES persons(id),
    verified              INTEGER,          -- 0/1 boolean, normalized from Y/N/Yes/No
    projects_completed    INTEGER
);

-- Task 3: audio submissions, linked back to a person from Task 1's table.
CREATE TABLE IF NOT EXISTS audio_submissions (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id           INTEGER REFERENCES persons(id),
    submitted_name       TEXT NOT NULL,     -- name typed in the form (may differ from persons.full_name)
    submitted_phone      TEXT NOT NULL,
    file_path            TEXT NOT NULL,
    original_filename    TEXT,
    duration_sec         REAL,
    sample_rate_hz        INTEGER,
    bitrate_kbps          REAL,
    loudness_dbfs         REAL,
    quality_estimate      TEXT,             -- rough heuristic label, see audio_utils.py
    submitted_at          TEXT NOT NULL DEFAULT (datetime('now'))
);
