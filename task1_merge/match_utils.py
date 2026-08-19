"""
Cleaning + identity-matching helpers used by ingest.py.

Design decision (explained in DATA_ISSUES.md and the README):
We ONLY auto-merge two records when they share a STRONG key - a normalized
email or a normalized phone number. We deliberately do NOT auto-merge purely
on "same name + same city" because this dataset proves that's unsafe: it
contains two different real people both named "Arjun Mehta" in "Noida" with
two different phone numbers. Auto-merging those would silently combine two
different humans into one record - worse than leaving them as two records.

Instead, name+city matches that are NOT already merged by a strong key are
written to `possible_duplicates.csv` for a human to review. See
build_possible_duplicates() at the bottom of this file.
"""

import re
import difflib

# ---------------------------------------------------------------------------
# Normalizers - one job each, so they're easy to unit-test and explain.
# ---------------------------------------------------------------------------

def normalize_email(email):
    """Lowercase + strip. Returns None for blank/missing values."""
    if email is None:
        return None
    email = str(email).strip().lower()
    return email if email else None


def normalize_phone(phone):
    """
    Reduce any Indian phone format to its last 10 digits so
    '+91-9000000131', '919000000131', '09000000131' and '9000000131'
    all become '9000000131' and can be compared with a simple ==.
    Returns None for blank/missing values.
    """
    if phone is None:
        return None
    digits = re.sub(r"\D", "", str(phone))  # keep digits only
    if len(digits) < 10:
        return None
    return digits[-10:]


def normalize_name(name):
    """Trim whitespace and Title Case the name, e.g. 'RITU SHARMA ' -> 'Ritu Sharma'."""
    if name is None:
        return None
    name = re.sub(r"\s+", " ", str(name).strip())
    return name.title() if name else None


# A few city spellings/renames we know are the same place. This list was
# built by eyeballing the 3 CSVs - see DATA_ISSUES.md for the full list of
# raw values found.
CITY_ALIASES = {
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
    "gurgaon": "Gurugram",
    "gurugram": "Gurugram",
    "new delhi": "Delhi",
    "delhi": "Delhi",
    "noida": "Noida",
    "pune": "Pune",
    # "Delhi NCR" is intentionally NOT mapped to "Delhi" here - NCR is a wider
    # region that also covers Noida/Gurugram, so collapsing it would be a
    # guess, not a fact. Left as its own value; see DATA_ISSUES.md.
}


def normalize_city(city):
    """Lowercase/trim, then map known aliases to one canonical spelling."""
    if city is None:
        return None
    key = re.sub(r"\s+", " ", str(city).strip()).lower()
    if not key:
        return None
    return CITY_ALIASES.get(key, key.title())


def name_similarity(name_a, name_b):
    """0..1 similarity score between two already-normalized names."""
    if not name_a or not name_b:
        return 0.0
    return difflib.SequenceMatcher(None, name_a, name_b).ratio()


# ---------------------------------------------------------------------------
# Identity registry - builds the de-duplicated `persons` list in memory.
# ---------------------------------------------------------------------------

class PersonRegistry:
    """
    Keeps the growing list of de-duplicated persons plus fast lookup indexes
    by normalized email and normalized phone (our two "strong keys").
    """

    def __init__(self):
        self.persons = []          # list of dicts, index = person_id (0-based)
        self.by_email = {}         # normalized email -> person_id
        self.by_phone = {}         # normalized phone -> person_id

    def _new_person(self, name, email, phone, city, match_method):
        person_id = len(self.persons)
        self.persons.append({
            "id": person_id,
            "full_name": name,
            "email": email,
            "phone": phone,
            "city": city,
            "match_method": match_method,
            "sources": [],   # raw rows that contributed to this person
        })
        if email:
            self.by_email[email] = person_id
        if phone:
            self.by_phone[phone] = person_id
        return person_id

    def find_or_create(self, name, email, phone, city, source_file, raw_row):
        """
        Try to attach this row to an existing person via a strong key
        (email first, then phone). If neither matches, create a new person.
        Fills in missing email/phone/city on the existing person if this
        row supplies one it didn't have yet.
        """
        person_id = None
        method = "single-source"

        if email and email in self.by_email:
            person_id = self.by_email[email]
            method = "email"
        elif phone and phone in self.by_phone:
            person_id = self.by_phone[phone]
            method = "phone"

        if person_id is None:
            person_id = self._new_person(name, email, phone, city, method)
        else:
            person = self.persons[person_id]
            # Backfill any field the earlier record was missing.
            if email and not person["email"]:
                person["email"] = email
                self.by_email[email] = person_id
            if phone and not person["phone"]:
                person["phone"] = phone
                self.by_phone[phone] = person_id
            if city and not person["city"]:
                person["city"] = city
            if method != "single-source" and person["match_method"] == "single-source":
                person["match_method"] = method

        self.persons[person_id]["sources"].append({
            "source_file": source_file,
            "raw_name": raw_row.get("raw_name"),
            "raw_email": raw_row.get("raw_email"),
            "raw_phone": raw_row.get("raw_phone"),
            "raw_city": raw_row.get("raw_city"),
            "raw_row_json": raw_row.get("raw_row_json"),
            "profile": raw_row.get("profile"),  # task-specific extra fields
        })
        return person_id

    def build_possible_duplicates(self, name_threshold=0.85):
        """
        Second pass, run AFTER all 3 files are loaded: look for persons that
        were NOT merged by a strong key but have a suspiciously similar name.
        Returns a list of dicts for a human to review - never auto-merges.
        """
        flagged = []
        n = len(self.persons)
        for i in range(n):
            for j in range(i + 1, n):
                a, b = self.persons[i], self.persons[j]
                score = name_similarity(a["full_name"], b["full_name"])
                if score < name_threshold:
                    continue
                same_city = bool(a["city"]) and a["city"] == b["city"]
                flagged.append({
                    "person_id_a": a["id"],
                    "name_a": a["full_name"],
                    "city_a": a["city"],
                    "person_id_b": b["id"],
                    "name_b": b["full_name"],
                    "city_b": b["city"],
                    "name_similarity": round(score, 2),
                    "confidence": "high (same city)" if same_city else "low (different/unknown city)",
                })
        return flagged
