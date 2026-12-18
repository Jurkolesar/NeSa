"""One JPEG from the technician's published video track.

`frame_source` replaces the track in tests. The office stores nothing here;
the JPEG is only the body of POST /closeup.
"""

import asyncio
import io

room = None
frame_source = None


def jpeg_from_frame(frame) -> bytes:
    from PIL import Image
    from livekit import rtc

    # LiveKit refuses a convert into the format the frame already has.
    if int(getattr(frame, "type", -1)) == int(rtc.VideoBufferType.RGB24):
        rgb = frame
    else:
        rgb = frame.convert(rtc.VideoBufferType.RGB24)
    image = Image.frombytes("RGB", (rgb.width, rgb.height), bytes(rgb.data))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=80)
    return buffer.getvalue()


def worker_track(current=None):
    from livekit import rtc

    current = room if current is None else current
    if current is None:
        return None
    participants = getattr(current, "remote_participants", {}) or {}
    for participant in participants.values():
        identity = str(getattr(participant, "identity", ""))
        if identity.startswith("percept"):
            continue
        publications = getattr(participant, "track_publications", {}) or {}
        for publication in publications.values():
            track = getattr(publication, "track", None)
            if track is not None and getattr(track, "kind", None) == rtc.TrackKind.KIND_VIDEO:
                return track
    return None


async def jpeg_from_track(track, timeout=8):
    from livekit import rtc

    stream = rtc.VideoStream(track)
    try:
        event = await asyncio.wait_for(anext(stream), timeout)
    finally:
        await stream.aclose()
    return jpeg_from_frame(event.frame)


async def capture_jpeg():
    if frame_source is not None:
        data = frame_source()
        if asyncio.iscoroutine(data):
            data = await data
        return data
    track = worker_track()
    if track is None:
        return None
    return await jpeg_from_track(track)
