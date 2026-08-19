"""
Task 1 - Merge pipeline.

Reads the 3 messy CSVs, cleans known problems in each one, matches people
across files using strong keys (email / phone - see match_utils.py for why),
and writes ONE clean row per real person into consultbae.db.

Run it from the project root:
    python task1_merge/ingest.py
"""

import os
import sys
import json
import csv
from datetime import datetime

import pandas as pd

# Let this script find the sibling `db` package when run directly.
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.db import get_connection, init_db, BASE_DIR
from task1_merge.match_utils import (
    normalize_email, normalize_phone, normalize_name, normalize_city,
    PersonRegistry,
)

SOURCE1_PATH = os.path.join(BASE_DIR, "source1_naukri_applicants.csv")
SOURCE2_PATH = os.path.join(BASE_DIR, "source2_gig_workers.csv")
SOURCE3_PATH = os.path.join(BASE_DIR, "source3_cbnexus_contacts.csv")
DUPLICATES_REPORT_PATH = os.path.join(BASE_DIR, "possible_duplicates.csv")

# Every date format actually found in source1's "Applied Date" column.
# Tried in this order; first one that parses wins. Explicit list beats a
# "smart" auto-guesser here because the raw data mixes DD-MM-YYYY and
# MM/DD/YYYY, which a generic parser cannot tell apart reliably.
DATE_FORMATS = [
    "%Y-%m-%d",   # 2026-08-08
    "%d-%m-%Y",   # 24-07-2026
    "%m/%d/%Y",   # 07/13/2026
    "%d %b %Y",   # 7 Jul 2026
]


def parse_date(raw):
    raw = str(raw).strip()
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None  # couldn't parse - kept as NULL, logged as a data issue


def normalize_ctc(experience_years, current_ctc):
    """
    Data issue: roughly a third of 'Current CTC' values are tiny numbers
    (1.8, 4.2, 11.9...) sitting in the same range as 'Experience (Years)',
    while the rest are proper 6-digit rupee salaries. That strongly suggests
    those rows were typed in LPA (lakhs per annum) instead of plain rupees.
    Heuristic: any CTC under 100 is treated as LPA and scaled to rupees.
    This is a judgement call, not a certainty - flagged in DATA_ISSUES.md.
    """
    try:
        ctc = float(current_ctc)
    except (TypeError, ValueError):
        return None
    if ctc < 100:
        return round(ctc * 100000, 2)
    return ctc


def parse_rate_per_hour(rate_raw):
    """
    Normalizes source2's mixed pay-rate formats:
      '1415/hr'   -> 1415.0
      '15k/month' -> 15000 / 160 working hours ≈ 93.75/hr
    The 160 hrs/month figure is a stated assumption, not fact from the data.
    """
    if not rate_raw:
        return None
    raw = str(rate_raw).strip().lower()
    try:
        if raw.endswith("/hr"):
            return float(raw.replace("/hr", ""))
        if raw.endswith("/month"):
            monthly_text = raw.replace("/month", "").replace("k", "")
            monthly = float(monthly_text) * 1000
            return round(monthly / 160, 2)
    except ValueError:
        return None
    return None


def normalize_verified(value):
    """Y/N/Yes/No/yes/no, any casing -> 1/0. Unknown values -> None."""
    if value is None:
        return None
    v = str(value).strip().lower()
    if v in ("y", "yes"):
        return 1
    if v in ("n", "no"):
        return 0
    return None


# ---------------------------------------------------------------------------
# Per-source loaders. Each one fixes the specific data problems found in
# THAT file (see DATA_ISSUES.md for the full write-up).
# ---------------------------------------------------------------------------

def load_source1():
    df = pd.read_csv(SOURCE1_PATH)
    df = df.dropna(how="all")  # drop fully-blank trailing rows
    rows = []
    for _, r in df.iterrows():
        if pd.isna(r.get("Full Name")):
            continue
        rows.append({
            "raw_name": r.get("Full Name"),
            "raw_email": r.get("Email"),
            "raw_phone": r.get("Phone"),
            "raw_city": r.get("City"),
            "experience_years": r.get("Experience (Years)"),
            "current_ctc": r.get("Current CTC"),
            "applied_date": r.get("Applied Date"),
            "skills": r.get("Skills"),
            "raw_row_json": json.dumps(r.to_dict(), default=str),
        })
    return rows


def load_source2():
    df = pd.read_csv(SOURCE2_PATH)
    # Data issue: one fully-blank row (all columns empty) - drop it.
    df = df.dropna(how="all")

    rows = []
    for _, r in df.iterrows():
        values = list(r.values)
        email_val = r.get("email_id")

        # Data issue: at least one row has its columns rotated (the value
        # that belongs in skill_tags ends up in email_id, and everything
        # else shifts over by one). Detected by "email_id has no @" and
        # repaired by rotating the row's values left by one so they land
        # back in their real columns.
        if pd.isna(email_val) or "@" not in str(email_val):
            values = values[1:] + values[:1]

        email_id, worker_name, rate, location, status, skill_tags = values
        if pd.isna(email_id) or "@" not in str(email_id):
            continue  # still unusable after the repair attempt - skip it

        rows.append({
            "raw_name": worker_name,
            "raw_email": email_id,
            "raw_phone": None,          # source2 has no phone column at all
            "raw_city": location,
            "rate_raw": rate,
            "status": status,
            "skill_tags": skill_tags,
            "raw_row_json": json.dumps(dict(zip(
                ["email_id", "worker_name", "rate", "location", "status", "skill_tags"],
                values)), default=str),
        })
    return rows


def load_source3():
    df = pd.read_csv(SOURCE3_PATH)
    header = list(df.columns)
    rows = []
    for _, r in df.iterrows():
        values = [r.get(c) for c in header]
        # Data issue: the file has its header row repeated in the middle
        # (as if two exports were concatenated). Any data row whose values
        # equal the header itself is that duplicated header - skip it.
        if [str(v) for v in values] == header:
            continue
        if pd.isna(r.get("Name")):
            continue
        rows.append({
            "raw_name": r.get("Name"),
            "raw_email": None,          # source3 has no email column at all
            "raw_phone": r.get("Phone Number"),
            "raw_city": r.get("City"),
            "verified": r.get("Verified"),
            "projects_completed": r.get("Projects Completed"),
            "raw_row_json": json.dumps(r.to_dict(), default=str),
        })
    return rows


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def reset_merge_tables():
    """
    Makes this script safe to re-run. Without this, running ingest.py twice
    would re-INSERT all 60 people a second time instead of replacing them,
    silently doubling the persons table (this actually happened once while
    building this project - see the README stuck log).
    Only wipes rows this script itself owns (match_method != 'audio-app'),
    so it never touches people/submissions created by the Task 3 audio app.
    """
    conn = get_connection()
    conn.execute("DELETE FROM person_sources WHERE person_id IN (SELECT id FROM persons WHERE match_method != 'audio-app')")
    conn.execute("DELETE FROM applicant_profile WHERE person_id IN (SELECT id FROM persons WHERE match_method != 'audio-app')")
    conn.execute("DELETE FROM gig_worker_profile WHERE person_id IN (SELECT id FROM persons WHERE match_method != 'audio-app')")
    conn.execute("DELETE FROM cbnexus_profile WHERE person_id IN (SELECT id FROM persons WHERE match_method != 'audio-app')")
    conn.execute("DELETE FROM persons WHERE match_method != 'audio-app'")
    conn.commit()
    conn.close()


def run():
    init_db()
    reset_merge_tables()
    registry = PersonRegistry()

    # --- Source 1: naukri applicants (has email + phone -> richest anchor) ---
    s1_rows = load_source1()
    for row in s1_rows:
        email = normalize_email(row["raw_email"])
        phone = normalize_phone(row["raw_phone"])
        name = normalize_name(row["raw_name"])
        city = normalize_city(row["raw_city"])
        registry.find_or_create(name, email, phone, city, "source1_naukri_applicants.csv", {
            **row,
            "profile": {
                "table": "applicant_profile",
                "experience_years": row["experience_years"],
                "current_ctc": normalize_ctc(row["experience_years"], row["current_ctc"]),
                "applied_date": parse_date(row["applied_date"]),
                "skills": row["skills"],
            },
        })

    # --- Source 2: gig workers (email only, no phone) ---
    s2_rows = load_source2()
    for row in s2_rows:
        email = normalize_email(row["raw_email"])
        name = normalize_name(row["raw_name"])
        city = normalize_city(row["raw_city"])
        registry.find_or_create(name, email, None, city, "source2_gig_workers.csv", {
            **row,
            "profile": {
                "table": "gig_worker_profile",
                "rate_raw": row["rate_raw"],
                "rate_per_hour_inr": parse_rate_per_hour(row["rate_raw"]),
                "status": str(row["status"]).strip().lower() if row["status"] else None,
                "skill_tags": row["skill_tags"],
            },
        })

    # --- Source 3: CBNexus contacts (phone only, no email) ---
    s3_rows = load_source3()
    for row in s3_rows:
        phone = normalize_phone(row["raw_phone"])
        name = normalize_name(row["raw_name"])
        city = normalize_city(row["raw_city"])
        registry.find_or_create(name, None, phone, city, "source3_cbnexus_contacts.csv", {
            **row,
            "profile": {
                "table": "cbnexus_profile",
                "verified": normalize_verified(row["verified"]),
                "projects_completed": row["projects_completed"],
            },
        })

    # --- Write everything to SQLite ---
    conn = get_connection()
    cur = conn.cursor()
    for person in registry.persons:
        cur.execute(
            "INSERT INTO persons (full_name, email, phone, city, match_method) "
            "VALUES (?, ?, ?, ?, ?)",
            (person["full_name"], person["email"], person["phone"], person["city"], person["match_method"]),
        )
        person_id = cur.lastrowid

        for src in person["sources"]:
            cur.execute(
                "INSERT INTO person_sources (person_id, source_file, raw_name, raw_email, raw_phone, raw_city, raw_row_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (person_id, src["source_file"], src["raw_name"], src["raw_email"],
                 src["raw_phone"], src["raw_city"], src["raw_row_json"]),
            )
            profile = src["profile"]
            if profile["table"] == "applicant_profile":
                cur.execute(
                    "INSERT OR REPLACE INTO applicant_profile (person_id, experience_years, current_ctc, applied_date, skills) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (person_id, profile["experience_years"], profile["current_ctc"],
                     profile["applied_date"], profile["skills"]),
                )
            elif profile["table"] == "gig_worker_profile":
                cur.execute(
                    "INSERT OR REPLACE INTO gig_worker_profile (person_id, rate_raw, rate_per_hour_inr, status, skill_tags) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (person_id, profile["rate_raw"], profile["rate_per_hour_inr"],
                     profile["status"], profile["skill_tags"]),
                )
            elif profile["table"] == "cbnexus_profile":
                cur.execute(
                    "INSERT OR REPLACE INTO cbnexus_profile (person_id, verified, projects_completed) "
                    "VALUES (?, ?, ?)",
                    (person_id, profile["verified"], profile["projects_completed"]),
                )

    conn.commit()
    conn.close()

    # --- Possible-duplicates review file (never auto-merged, see match_utils.py) ---
    flagged = registry.build_possible_duplicates()
    with open(DUPLICATES_REPORT_PATH, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=[
            "person_id_a", "name_a", "city_a", "person_id_b", "name_b", "city_b",
            "name_similarity", "confidence",
        ])
        writer.writeheader()
        writer.writerows(flagged)

    print(f"Loaded {len(s1_rows)} rows from source1, {len(s2_rows)} from source2, {len(s3_rows)} from source3.")
    print(f"Merged into {len(registry.persons)} unique persons.")
    print(f"Flagged {len(flagged)} possible-duplicate pairs for manual review -> {DUPLICATES_REPORT_PATH}")


if __name__ == "__main__":
    run()
