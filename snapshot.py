"""Grab one frame from a Roku Smart Home camera and save it as a JPEG.

Usage:
    python3 snapshot.py "Front door" front-door.jpg

Requires a saved roku-smarthome session (run `roku-smarthome login`
first; see README).
"""
import asyncio
import sys

from roku_webrtc import RokuCameraClient

# The first frames off a cold camera connection can be dark or partial;
# frame 25 is reliably a settled picture.
FRAME_NUMBER = 25


async def main() -> None:
    name = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else "snapshot.jpg"
    client = RokuCameraClient()
    pc, tracks = await client.connect(name)
    try:
        track = tracks["video"]
        for i in range(FRAME_NUMBER):
            frame = await asyncio.wait_for(track.recv(), timeout=15)
        frame.to_image().save(out, format="JPEG")
        print(f"saved {out}: {frame.width}x{frame.height} from {name!r}")
    finally:
        await pc.close()


if __name__ == "__main__":
    asyncio.run(main())
