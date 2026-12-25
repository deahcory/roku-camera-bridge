"""WebRTC client for Roku Smart Home cameras.

Roku's own Home Assistant story ends at media players: the cameras are a
separate ecosystem with no public API. But the Roku Smart Home web app at
my.roku.com/smarthome shows live camera video in the browser, which means
the whole flow runs over inspectable web protocols. This module speaks
them directly:

1. Session: the `ks.session` cookie from a my.roku.com/smarthome sign-in,
   handled by the `roku-smarthome` package (run its `login` first).
2. Stream info: GET /smarthome/api/v1/leaves/{leafId}/streams?leafType=device
   returns the camera's deviceId, a TURN server, a signaling URL, and a
   short-lived signal token.
3. CSRF pairing: GET /smarthome/api/v1/csrf returns a token AND sets a
   `_csrf` cookie. The signaling POST is rejected with 403 Forbidden
   unless the request carries both the cookie and the matching
   X-CSRF-Token header (double-submit). This is the step that stops
   every naive attempt.
4. Signaling: POST /smarthome/api/v1/signaling with the signal token as a
   Bearer credential and a body of
   {signalingUrl, remotePayload: {action: "offer", deviceId, sdp}}.
   The response carries the camera's SDP answer.
5. Media: standard WebRTC from there (aiortc here). The camera sends
   H.264 video and narrowband audio.

See PROTOCOL.md for the full protocol notes, including thumbnails and
recorded-event clips over the account websocket.
"""

import asyncio
import uuid

import requests
from aiortc import (
    RTCConfiguration,
    RTCIceServer,
    RTCPeerConnection,
    RTCSessionDescription,
)
from roku_smarthome import RokuSmartHome

BASE = "https://my.roku.com/smarthome"
ORIGIN_HDR = {"Origin": "https://my.roku.com", "Referer": "https://my.roku.com/smarthome"}


class RokuCameraClient:
    """One client per Roku account session. Cameras are addressed by the
    name shown in the Roku Smart Home app."""

    def __init__(self, roku: RokuSmartHome | None = None):
        self.roku = roku or RokuSmartHome()
        self._session: requests.Session | None = None
        self._csrf: str | None = None

    def _http(self) -> requests.Session:
        """A cookie-jar session seeded from the saved roku-smarthome
        cookies, with the CSRF cookie pairing in place."""
        if self._session is None:
            s = requests.Session()
            for k, v in self.roku._read_cookie_file().items():
                s.cookies.set(k, v, domain=".roku.com")
            s.headers.update({"User-Agent": "Mozilla/5.0"})
            cr = s.get(f"{BASE}/api/v1/csrf", headers=ORIGIN_HDR, timeout=30)
            try:
                self._csrf = cr.json().get("csrf")
            except Exception:
                self._csrf = None
            self._session = s
        return self._session

    def stream_info(self, camera_name: str) -> tuple[object, dict]:
        cam = self.roku.get(camera_name)
        r = self._http().get(
            f"{BASE}/api/v1/leaves/{cam.id}/streams?leafType=device",
            headers={"x-request-id": str(uuid.uuid4())},
            timeout=30,
        )
        r.raise_for_status()
        return cam, r.json()[0]

    async def connect(self, camera_name: str):
        """Negotiate a WebRTC session with the camera.

        Returns (peer_connection, tracks) where tracks maps "video" and
        "audio" to aiortc MediaStreamTracks. Caller owns closing the
        peer connection.
        """
        _, info = self.stream_info(camera_name)
        ice = [
            RTCIceServer(
                urls=s["url"], username=s.get("username"), credential=s.get("credential")
            )
            for s in info["servers"]
        ]
        pc = RTCPeerConnection(RTCConfiguration(iceServers=ice))
        tracks: dict = {}

        @pc.on("track")
        def on_track(track):
            tracks[track.kind] = track

        pc.addTransceiver("video", direction="recvonly")
        pc.addTransceiver("audio", direction="recvonly")
        offer = await pc.createOffer()
        await pc.setLocalDescription(offer)
        for _ in range(150):
            if pc.iceGatheringState == "complete":
                break
            await asyncio.sleep(0.1)

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {info['signalToken']}",
            "x-request-id": str(uuid.uuid4()),
            **ORIGIN_HDR,
        }
        if self._csrf:
            headers["X-CSRF-Token"] = self._csrf
        body = {
            "signalingUrl": info["signalingUrl"],
            "remotePayload": {
                "action": "offer",
                "deviceId": info["deviceId"],
                "sdp": pc.localDescription.sdp,
            },
        }
        resp = self._http().post(
            f"{BASE}/api/v1/signaling", headers=headers, json=body, timeout=30
        )
        if resp.status_code != 200:
            await pc.close()
            raise RuntimeError(f"signaling failed: {resp.status_code} {resp.text[:200]}")
        await pc.setRemoteDescription(
            RTCSessionDescription(sdp=resp.json().get("sdp"), type="answer")
        )
        for _ in range(200):
            if "video" in tracks:
                break
            await asyncio.sleep(0.1)
        if "video" not in tracks:
            await pc.close()
            raise RuntimeError(f"no video track; connection {pc.connectionState}")
        return pc, tracks
