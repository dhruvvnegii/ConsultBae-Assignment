"""
Task 3 - audio feature extraction.

Takes a saved audio file (webm/wav/mp3/ogg, whatever the browser or an
upload hands us) and pulls out duration, sample rate, bitrate and loudness
(dBFS), plus a rough quality guess. Using pydub here since it wraps ffmpeg
and gets us all of that in a handful of lines for any common format,
instead of writing a decoder ourselves. ffmpeg needs to be on PATH - see
the README.
"""

import glob
import os
import shutil

from pydub import AudioSegment


def _locate_ffmpeg():
    """
    pydub looks up both `ffmpeg` and `ffprobe` by name on PATH - ffprobe is
    what it uses to read metadata for compressed formats like browser-
    recorded .webm (plain .wav skips this step entirely, which is why a
    quick wav test can pass while a real recording still fails). There's
    no "set the path directly" option for ffprobe the way there is for
    ffmpeg's converter, so if either isn't resolvable yet - e.g. this
    process started before ffmpeg was installed - fall back to the
    default winget install folder and prepend it to PATH ourselves.
    """
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return  # already on PATH, nothing to do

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

    quality_estimate = estimate_quality(loudness_dbfs)

    return {
        "duration_sec": duration_sec,
        "sample_rate_hz": sample_rate_hz,
        "bitrate_kbps": bitrate_kbps,
        "loudness_dbfs": loudness_dbfs,
        "quality_estimate": quality_estimate,
    }


def estimate_quality(loudness_dbfs):
    """
    Rough heuristic, not real noise analysis - just buckets the clip by
    overall loudness. A proper noise estimate would need an SNR calculation
    against a measured noise floor, which felt like overkill for this.
    """
    if loudness_dbfs <= -45:
        return "low (very quiet / possibly silent recording)"
    if loudness_dbfs <= -25:
        return "medium (quiet - background noise may dominate)"
    return "good (clear signal level)"
