"""
Task 3 - Mini audio collection app.

Two pages:
  GET  /              -> submission form (name, phone, record-or-upload audio)
  POST /submit         -> saves the audio, extracts its properties, stores a
                          row in the SAME persons table Task 1 built
  GET  /submissions     -> lists every submission with a play button + properties

Run from the project root:
    python task3_audio_app/app.py
Then open http://127.0.0.1:5000
"""

import os
import sys
import uuid

from flask import Flask, request, render_template, redirect, url_for, send_from_directory, flash

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.db import get_connection, init_db
from task1_merge.match_utils import normalize_phone, normalize_name
from task3_audio_app.audio_utils import extract_audio_features

UPLOAD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED_EXTENSIONS = {"webm", "wav", "mp3", "ogg", "m4a"}

app = Flask(__name__)
app.secret_key = "dev-only-secret-key"  # fine for a local take-home demo, not for real prod use


def allowed_file(filename):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return ext in ALLOWED_EXTENSIONS


def find_or_create_person_by_phone(name, phone):
    """
    Reuses Task 1's exact phone-matching rule: if this phone number already
    belongs to someone in the merged database, attach this submission to
    that same person instead of creating a duplicate.
    """
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT id FROM persons WHERE phone = ?", (phone,))
    row = cur.fetchone()
    if row:
        person_id = row["id"]
    else:
        cur.execute(
            "INSERT INTO persons (full_name, email, phone, city, match_method) VALUES (?, NULL, ?, NULL, 'audio-app')",
            (name, phone),
        )
        person_id = cur.lastrowid
        conn.commit()
    conn.close()
    return person_id


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/submit", methods=["GET"])
def submit_get_redirect():
    # A refresh/back-navigation on this URL is a plain GET, which this route
    # doesn't otherwise handle - send the user back to the form instead of
    # showing a bare "Method Not Allowed" page.
    return redirect(url_for("index"))


@app.route("/submit", methods=["POST"])
def submit():
    raw_name = request.form.get("name", "").strip()
    raw_phone = request.form.get("phone", "").strip()
    audio_file = request.files.get("audio")

    if not raw_name or not raw_phone:
        flash("Name and phone number are both required.")
        return redirect(url_for("index"))

    # Reuses the exact same rule Task 1 uses to key on a phone number: strip
    # everything but digits and keep the last 10. If that doesn't produce a
    # real 10-digit number, reject the submission outright instead of
    # silently saving it with an unusable phone number (that used to happen
    # here - e.g. a 7-digit typo was accepted and stored as-is).
    phone = normalize_phone(raw_phone)
    if not phone:
        flash("Please enter a valid 10-digit phone number.")
        return redirect(url_for("index"))

    if not audio_file or audio_file.filename == "":
        flash("Please record or upload an audio clip before submitting.")
        return redirect(url_for("index"))

    if not allowed_file(audio_file.filename):
        flash("Unsupported audio format. Try webm, wav, mp3, ogg or m4a.")
        return redirect(url_for("index"))

    # Save with a random filename so two people submitting "recording.webm"
    # at the same time never overwrite each other.
    ext = audio_file.filename.rsplit(".", 1)[-1].lower()
    stored_filename = f"{uuid.uuid4().hex}.{ext}"
    saved_path = os.path.join(UPLOAD_DIR, stored_filename)
    audio_file.save(saved_path)

    try:
        features = extract_audio_features(saved_path)
    except Exception as exc:
        # Most common cause locally: ffmpeg isn't installed / not on PATH.
        flash(f"Could not analyze this audio file ({exc}). Is ffmpeg installed and on PATH?")
        try:
            os.remove(saved_path)
        except OSError:
            # On Windows the file can briefly still be held by the ffmpeg
            # process that just failed - not worth failing the request over
            # a leftover temp file, so just leave it behind.
            pass
        return redirect(url_for("index"))

    name = normalize_name(raw_name)
    person_id = find_or_create_person_by_phone(name, phone)

    conn = get_connection()
    conn.execute(
        """INSERT INTO audio_submissions
           (person_id, submitted_name, submitted_phone, file_path, original_filename,
            duration_sec, sample_rate_hz, bitrate_kbps, loudness_dbfs, quality_estimate)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (person_id, raw_name, raw_phone, stored_filename, audio_file.filename,
         features["duration_sec"], features["sample_rate_hz"], features["bitrate_kbps"],
         features["loudness_dbfs"], features["quality_estimate"]),
    )
    conn.commit()
    conn.close()

    flash("Submission received - thank you!")
    return redirect(url_for("submissions"))


@app.route("/submissions")
def submissions():
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM audio_submissions ORDER BY submitted_at DESC"
    ).fetchall()
    conn.close()
    return render_template("submissions.html", submissions=rows)


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
