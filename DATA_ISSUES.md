# Task 4 — Data issues report

Every problem found across the 3 CSVs, and exactly what the code in `task1_merge/` does about it. Grouped by file.

## source1_naukri_applicants.csv

| # | Issue | Example | What I did |
|---|-------|---------|------------|
| 1 | Phone numbers in 4 different formats: plain 10-digit, `+91` prefix, `91` prefix, leading `0` | `9000000237`, `+919000000254`, `09000000287` | `normalize_phone()` strips all non-digits and keeps the last 10 digits, so all 4 formats become the same key. |
| 2 | City names inconsistent casing and stray whitespace | `GURGAON`, `gurugram `, `Noida `, `pune` | `normalize_city()` trims whitespace and title-cases. |
| 3 | Same city, two different spellings (real-world city renames) | `Gurgaon` vs `Gurugram`, `Bangalore` vs `Bengaluru` (source2) | `CITY_ALIASES` map in `match_utils.py` collapses known synonyms to one canonical spelling. |
| 4 | "Delhi", "New Delhi", "Delhi NCR" used inconsistently | rows 12, 14, 17 vs 18, 36, 43 | "New Delhi" → "Delhi" (clear synonym). "Delhi NCR" is **deliberately left separate** — NCR is a wider region that also covers Noida/Gurugram, so collapsing it into "Delhi" would be a guess, not a fact. |
| 5 | Dates in at least 4 different formats in one column | `24-07-2026` (DD-MM-YYYY), `2026-08-08` (ISO), `7 Jul 2026`, `07/13/2026` (MM/DD/YYYY) | `parse_date()` tries an explicit, ordered list of `strptime` formats rather than a "smart" guesser, because the DD-MM vs MM-DD ambiguity can only be resolved by knowing which separator implies which format (confirmed by looking for day values >12 in each format, e.g. `07/13/2026` can only be month/day). All dates normalized to `YYYY-MM-DD`. |
| 6 | "Current CTC" column mixes real rupee salaries with what look like LPA (lakhs/year) figures | Most rows: `417964`, `775670` (rupees). ~15 rows: `4.2`, `8.3`, `11.2`, `6.1` (too small to be a real salary, same scale as the Experience column next to it) | `normalize_ctc()`: any value under 100 is treated as "entered in lakhs" and multiplied by 100,000. **This is a heuristic, not a certainty** — flagged here explicitly rather than silently trusted. |
| 7 | Exact duplicate person, spelled two ways, inside the same file | Row 25 `R. Verma` and row 31 `Rohit Verma` — identical email `rohit.verma13@mailtest.example.org` and identical phone | Because matching keys on normalized **email**, both rows collapse into one person automatically — the name typo doesn't matter. |
| 8 | Same person, two different emails, one clearly an "alt" address | Row 14 `nikhil.malhotra41@...`; separately rows 27/37 `Nikhil Chopra` at `alt.nikhil.chopra70@example.com` and `nikhil.chopra70@example.com`, same phone `09000000103` | Matching also keys on normalized **phone**, so the two Nikhil Chopra rows merge into one person via the shared phone number even though the emails differ. |
| 9 | Skill names capitalized inconsistently vs source2 | `LangChain`, `REST APIs` here vs `langchain`, `rest apis` in source2 | Left as-is per source (stored in separate `applicant_profile.skills` / `gig_worker_profile.skill_tags` columns) rather than force-merged into one skills list, since the two files may mean slightly different things by "skill". Called out here as a known inconsistency rather than silently normalized, to avoid overstating confidence. |

## source2_gig_workers.csv

| # | Issue | Example | What I did |
|---|-------|---------|------------|
| 10 | One completely blank row | Row 12 | Dropped (`df.dropna(how="all")`). |
| 11 | One row with all columns rotated (shifted), producing a garbled duplicate | Row 20: `"react, javascript, mysql", ISHA.CHOPRA95@..., Isha Chopra, 1406/hr, Pune, active` — this is row 7's data with every value shifted one column to the right | Detected because `email_id` doesn't contain `@`; repaired by rotating the row's values left by one so they land back in the correct columns. After the fix it's recognized as a duplicate of the existing Isha Chopra record (same email) and merges cleanly. |
| 12 | Emails in inconsistent case, some fully UPPERCASE | `ISHA.CHOPRA95@MAILTEST.EXAMPLE.ORG` vs lowercase in source1 | `normalize_email()` lowercases everything before matching, so case never breaks a match. |
| 13 | Pay rate mixes hourly and monthly units in one column | `1415/hr` vs `15k/month` | `parse_rate_per_hour()` converts both to an estimated INR/hour figure (monthly ÷ 160 working hours — a stated assumption, not a fact from the data) so rates are actually comparable. Raw value is also kept (`rate_raw`) so nothing is lost. |
| 14 | Status values inconsistent case, plus an undocumented extra status | `Active` / `active` / `ACTIVE` / `Inactive`, and `paused` (not just active/inactive) | Lowercased/trimmed. `paused` is kept as its own distinct value rather than collapsed into `inactive` — it clearly means something different (temporarily off, not permanently gone), and guessing otherwise would lose information. |
| 15 | Two different cities for the same place | `bangalore` vs `Bengaluru` | Same `CITY_ALIASES` map as source1. |

## source3_cbnexus_contacts.csv

| # | Issue | Example | What I did |
|---|-------|---------|------------|
| 16 | The CSV header row is repeated in the middle of the file (looks like two exports got concatenated) | Row 16: `Name,Phone Number,City,Verified,Projects Completed` appears again as a data row | Detected by comparing each row's values against the header itself; any row that's an exact copy of the header is dropped. |
| 17 | Names in inconsistent case, several fully UPPERCASE | `RITU SHARMA`, `SAHIL MALHOTRA` vs `Rohit Nair` | `normalize_name()` title-cases every name. |
| 18 | Phone numbers in 3 different formats | `9000000268` / `919000000231` / `+91-9000000131` | Same `normalize_phone()` as source1 — last 10 digits wins regardless of prefix/punctuation. |
| 19 | "Verified" column uses two different boolean spellings | `Y`/`N` in some rows, `Yes`/`No`/`yes` in others | `normalize_verified()` maps every casing of `y`/`yes` → `1` and `n`/`no` → `0`. |
| 20 | No email column at all in this file | — | Handled structurally: source3 can only be matched to the other files by **phone**, never by email (see below). |

## Cross-file issue: no shared ID, and a genuine name-collision trap

- Source1 has **email + phone**. Source2 has **email only**. Source3 has **phone only**. There is no column common to all three, exactly as the assignment says.
- My matching therefore only trusts two "strong" keys — normalized email and normalized phone — and only auto-merges two rows when one of those matches exactly. See `task1_merge/match_utils.py` for the full reasoning.
- **I deliberately did NOT auto-merge purely on "same name + same city."** This dataset proves that's unsafe: it contains **two different real people, both named "Arjun Mehta", both in "Noida"**, with two different phone numbers (source1/source3 pair on `...131`, a separate source3 row on `...272`). Auto-merging by name would have silently combined two different humans into one record — worse than under-merging.
- Instead, `PersonRegistry.build_possible_duplicates()` runs a second pass over the final merged persons and flags any pair with a very similar name into `possible_duplicates.csv`, tagged "high confidence" (same city too) or "low confidence" (name only). Running the pipeline on this data produces **9 flagged pairs**, including the Arjun Mehta case (correctly NOT merged) and several genuine likely-duplicates that had no shared strong key to merge on automatically (e.g. `Manish Bhatia`, `Divya Chopra`, `Karan Chopra`, `Vikram Mehta` — each appears once in source2 by email only and once in source3 by phone only, with nothing to bridge them). Those are left for a human to review rather than guessed at by the code.

## Summary

- **60 unique persons** merged from 42 + 31 + 30 = 103 raw rows.
- 16 people matched across files by email, 11 by phone, 33 appeared in only one source.
- 9 possible-duplicate pairs flagged for manual review, never silently auto-merged.
