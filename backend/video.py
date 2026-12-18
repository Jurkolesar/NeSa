"""Decode a small uploaded clip into timestamped JPEGs without external inputs."""

import base64
import shutil
import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path
from threading import BoundedSemaphore

from fastapi import HTTPException

_decoder = BoundedSemaphore(1)


def executable():
    if binary := shutil.which("ffmpeg"):
        return binary
    try:
        from imageio_ffmpeg import get_ffmpeg_exe

        return get_ffmpeg_exe()
    except (ImportError, RuntimeError):
        raise HTTPException(503, "Video decoder unavailable") from None


def extract_frames(video, folder, limit):
    """Return the clip digest; JPEG indices are seconds from the first frame."""
    if len(video.data) > 4 * ((limit + 2) // 3):
        raise HTTPException(413, "Video exceeds 3 MiB")
    try:
        data = base64.b64decode(video.data, validate=True)
    except ValueError:
        raise HTTPException(422, "Invalid video encoding") from None
    if len(data) > limit:
        raise HTTPException(413, "Video exceeds 3 MiB")
    suffix = Path(video.name).suffix.lower()
    if suffix in {".mp4", ".mov"} and data[4:8] == b"ftyp":
        demuxer = "mov"
    elif suffix == ".webm" and data.startswith(b"\x1aE\xdf\xa3"):
        demuxer = "matroska"
    else:
        raise HTTPException(422, "Upload an MP4, MOV or WebM video")

    # Seekable stdin supports MP4 metadata at EOF. The decoder may read only
    # that descriptor, never a URL, path or playlist supplied by the upload.
    args = [
        executable(), "-nostdin", "-loglevel", "error", "-xerror",
        "-max_alloc", "67108864", "-max_pixels", "9437184",
        "-threads", "1", "-filter_threads", "1", "-max_streams", "16",
        "-protocol_whitelist", "fd", "-f", demuxer, "-i", "fd:",
        "-map", "0:V:0", "-an", "-sn", "-dn", "-map_metadata", "-1",
        "-vf", ("setpts=PTS-STARTPTS,fps=1:start_time=0:round=up,"
        "scale='min(1280,iw)':'min(1280,ih)':force_original_aspect_ratio=decrease"),
        "-frames:v", "30", "-threads", "1", "-q:v", "3", "-start_number", "0", "%02d.jpg",
    ]
    if not _decoder.acquire(blocking=False):
        raise HTTPException(409, "Video processing in progress")
    try:
        with tempfile.TemporaryFile() as source:
            source.write(data)
            source.seek(0)
            subprocess.run(
                args, cwd=folder, stdin=source, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, timeout=15, check=True,
            )
    except subprocess.SubprocessError:
        raise HTTPException(422, "Invalid video or decoding limit exceeded") from None
    except OSError:
        raise HTTPException(503, "Video decoder unavailable") from None
    finally:
        _decoder.release()
    if not (folder / "00.jpg").is_file():
        raise HTTPException(422, "No video frames found")
    return sha256(data).digest()
