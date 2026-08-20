"""
Task 2 support service - a tiny HTTP API that n8n calls.

n8n doesn't talk to SQLite directly, so this is the bridge: send it
{name, email, phone} from an incoming row and it tells you whether that
person is already in consultbae.db, reusing the same normalize_email /
normalize_phone from Task 1 so both places agree on what counts as a match.

Run it before testing/recording the n8n flow:
    python task2_automation/duplicate_check_api.py
It listens on http://127.0.0.1:5001

Endpoint:
    POST /api/check-duplicate
    body: {"name": "...", "email": "...", "phone": "..."}
    response: {
        "is_duplicate": true/false,
        "matched_person": {id, full_name, email, phone, city} or null,
        "matched_on": "email" | "phone" | null
    }
"""

import os
import sys

from flask import Flask, request, jsonify

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.db import get_connection, init_db
from task1_merge.match_utils import normalize_email, normalize_phone

app = Flask(__name__)


@app.route("/api/check-duplicate", methods=["POST"])
def check_duplicate():
    body = request.get_json(force=True, silent=True) or {}
    email = normalize_email(body.get("email"))
    phone = normalize_phone(body.get("phone"))

    conn = get_connection()
    match = None
    matched_on = None

    if email:
        row = conn.execute("SELECT * FROM persons WHERE email = ?", (email,)).fetchone()
        if row:
            match, matched_on = dict(row), "email"

    if match is None and phone:
        row = conn.execute("SELECT * FROM persons WHERE phone = ?", (phone,)).fetchone()
        if row:
            match, matched_on = dict(row), "phone"

    conn.close()

    return jsonify({
        "is_duplicate": match is not None,
        "matched_person": match,
        "matched_on": matched_on,
    })


if __name__ == "__main__":
    init_db()
    app.run(port=5001, debug=True)
