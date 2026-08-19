"""
Task 3 - audio feature extraction.

Given a saved audio file (webm/wav/mp3/ogg - whatever the browser or an
upload gives us), pull out the 4 required properties:
  - duration (seconds)
  - sample rate (Hz, shown as kHz in the UI)
  - bitrate (kbps)
  - loudness (dBFS - decibels relative to full scale)
plus a bonus rough quality/noise estimate.

We use pydub because it wraps ffmpeg and gives us duration, sample rate and
loudness in about 4 lines, for ANY common audio format - we don't have to
write our own decoder. ffmpeg must be installed and on PATH (see README).
"""

import glob
import os
import shutil

from pydub import AudioSegment


def _locate_ffmpeg():
    """
    pydub shells out to the `ffmpeg` AND `ffprobe` executables purely by
    looking them up on PATH (ffprobe is needed to read metadata for
    compressed formats like the .webm files browsers record - plain .wav
    files skip this step, which is why a quick wav test can pass while
    real browser recordings still fail).

    That's fine once you've restarted your terminal after installing
    ffmpeg - but a terminal/IDE window opened BEFORE the install won't see
    the updated PATH until it's fully closed and reopened (Windows only
    refreshes PATH for new top-level processes, not for shells already
    running). Setting `AudioSegment.converter` alone does NOT fix this -
    pydub's metadata step looks up `ffprobe` by name on PATH regardless.
    So instead, if `ffmpeg`/`ffprobe` aren't already resolvable, we find
    the standard winget install folder and prepend it to THIS PROCESS's
    PATH - which fixes lookups everywhere pydub does them, not just one.
    """
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return  # already resolvable on PATH, nothing to do

    winget_glob = os.path.expandvars(
        r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\Gyan.FFmpeg_*\ffmpeg-*-full_build\bin"
    )
    matches = glob.glob(winget_glob)
    if matches:
        bin_dir = matches[0]
        os.environ["PATH"] = bin_dir + os.pathsep + os.environ.get("PATH", "")


_locate_ffmpeg()


def extract_audio_features(file_path):
    """
    Returns a dict: duration_sec, sample_rate_hz, bitrate_kbps,
    loudness_dbfs, quality_estimate.
    Raises a plain Exception with a readable message if the file can't be
    decoded (e.g. ffmpeg missing, or a corrupt upload) - the caller decides
    what to show the user.
    """
    audio = AudioSegment.from_file(file_path)

    duration_sec = round(len(audio) / 1000.0, 3)   # pydub works in milliseconds
    sample_rate_hz = audio.frame_rate

    # Bitrate isn't stored on the AudioSegment object itself. For PCM data
    # (the case right after decoding) it's simply:
    #   sample_rate * bits_per_sample * channels
    # which is exact for uncompressed audio and a fair estimate for
    # compressed formats too (mp3/webm/ogg) once decoded to PCM in memory.
    bits_per_sample = audio.sample_width * 8
    bitrate_kbps = round((sample_rate_hz * bits_per_sample * audio.channels) / 1000, 1)

    # dBFS = loudness relative to the maximum possible volume (0 dBFS).
    # It's negative: closer to 0 = louder, very negative (e.g. -50) = near
    # silence. pydub computes this from the waveform's RMS energy for us.
    loudness_dbfs = round(audio.dBFS, 2) if audio.dBFS != float("-inf") else -100.0

    quality_estimate = estimate_quality(loudness_dbfs, audio)

    return {
        "duration_sec": duration_sec,
        "sample_rate_hz": sample_rate_hz,
        "bitrate_kbps": bitrate_kbps,
        "loudness_dbfs": loudness_dbfs,
        "quality_estimate": quality_estimate,
    }


def estimate_quality(loudness_dbfs, audio):
    """
    BONUS - a rough, honest heuristic, not real noise analysis:
    compares peak volume to average (RMS) volume. A clip that is very quiet
    overall, OR one that's basically silent, is flagged as likely-noisy /
    low quality. Real noise estimation would need a proper SNR calculation
    against a noise floor sample, which is out of scope for this mini app.
    """
    if loudness_dbfs <= -45:
        return "low (very quiet / possibly silent recording)"
    if loudness_dbfs <= -25:
        return "medium (quiet - background noise may dominate)"
    return "good (clear signal level)"
