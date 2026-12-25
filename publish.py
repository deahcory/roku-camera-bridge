"""Publish a Roku Smart Home camera as a standing RTSP stream.

Usage:
    python3 publish.py "Front door" rtsp://127.0.0.1:8554/frontdoor

Pairs with an RTSP server such as mediamtx: this script connects to the
camera over WebRTC, decodes the video, re-encodes it as H.264, and
publishes it to the given RTSP URL, reconnecting forever. Point Home
Assistant (Generic Camera), Frigate, VLC, or anything else that speaks
RTSP at the published path.

Audio is best effort: the cameras send 8 kHz audio whose timestamps
currently fight the muxer (see README, known issues), so audio failure
is logged and never takes the video down.

Requires a saved roku-smarthome session (run `roku-smarthome login`
first; see README).
"""
import asyncio
import sys
import time
from fractions import Fraction

import av

from roku_webrtc import RokuCameraClient

FPS = 20


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


async def publish_video(track, url, state):
    container = None
    stream = None
    counter = 0
    while True:
        frame = await track.recv()
        if container is None:
            container = av.open(
                url, mode="w", format="rtsp", options={"rtsp_transport": "tcp"}
            )
            stream = container.add_stream("libx264", rate=FPS)
            stream.width = frame.width
            stream.height = frame.height
            stream.pix_fmt = "yuv420p"
            stream.options = {"preset": "ultrafast", "tune": "zerolatency"}
            state["container"] = container
            log(f"publishing {frame.width}x{frame.height} -> {url}")
        new = frame.reformat(frame.width, frame.height, "yuv420p")
        new.pts = counter
        new.time_base = Fraction(1, FPS)
        counter += 1
        for pkt in stream.encode(new):
            container.mux(pkt)
        state["frames"] = counter


async def publish_audio(track, state):
    try:
        for _ in range(300):
            if state.get("container") is not None:
                break
            await asyncio.sleep(0.1)
        container = state.get("container")
        if container is None:
            return
        stream = None
        counter = 0
        while True:
            frame = await track.recv()
            if stream is None:
                stream = container.add_stream("aac", rate=frame.sample_rate)
                stream.layout = "mono" if frame.layout.nb_channels == 1 else "stereo"
                log(f"publishing audio {frame.sample_rate} Hz")
            frame.pts = counter
            frame.time_base = Fraction(1, frame.sample_rate)
            counter += frame.samples
            for pkt in stream.encode(frame):
                container.mux(pkt)
    except Exception as e:
        log("audio stopped:", type(e).__name__, str(e)[:200])


async def run_once(client, name, url):
    pc, tracks = await client.connect(name)
    log(f"connected to {name!r}")
    state = {}
    video_task = asyncio.create_task(publish_video(tracks["video"], url, state))
    audio_task = None
    if "audio" in tracks:
        audio_task = asyncio.create_task(publish_audio(tracks["audio"], state))
    try:
        await video_task
    finally:
        if audio_task is not None:
            audio_task.cancel()
        try:
            if state.get("container") is not None:
                state["container"].close()
        except Exception:
            pass
        await pc.close()


async def main() -> None:
    name, url = sys.argv[1], sys.argv[2]
    client = RokuCameraClient()
    log(f"bridge up for {name!r} -> {url}")
    while True:
        try:
            await run_once(client, name, url)
        except Exception as e:
            log("run failed:", type(e).__name__, str(e)[:240])
        log("reconnecting in 5 s")
        await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(main())
