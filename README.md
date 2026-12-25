# roku-camera-bridge

**Live video from Roku Smart Home cameras, outside Roku's app.**

Roku Smart Home cameras have no public API, no RTSP, and no Home
Assistant integration (the HA Roku integration covers media players
only). Roku announced in November 2026 that it is winding the Smart
Home line down. The cameras still work, and the web app at
my.roku.com/smarthome still shows their live feeds in a browser, which
means the whole flow runs over web protocols anyone can speak.

This project speaks them. It takes the session from the
[roku-smarthome](https://pypi.org/project/roku-smarthome/) package,
negotiates a standard WebRTC session with each camera through Roku's
own signaling service, and gives you the video: a single frame on
demand, or a standing RTSP stream you can feed to Home Assistant,
Frigate, VLC, or anything else that speaks RTSP.

Built and proven on a Roku Indoor Camera SE (CS1000X) and a Roku
Indoor Camera 360 SE (CP1000X) on 2026-12-24. Your hardware, your
account, your video.

## What you get

- `snapshot.py`: one JPEG from a named camera.
- `publish.py`: a persistent RTSP stream per camera, with automatic
  reconnect, ready to hand to a media server.
- `roku_webrtc.py`: the negotiation as a small reusable module.
- `PROTOCOL.md`: the full protocol map, including the thumbnail and
  recorded-event flows over the account websocket, for anyone building
  further.

## Setup

You need Python 3.11+ and a Roku Smart Home account with cameras.

```bash
pip install -r requirements.txt
```

Sign in once, using the roku-smarthome package. Roku's web sign-in
emails a verification code, so the session is captured as the
`ks.session` browser cookie. Follow that package's README: sign in at
my.roku.com/smarthome in your browser, copy the Cookie header from the
`leaves` request in dev tools, and feed it to:

```bash
roku-smarthome login
```

The cookie is a working login to your Roku account. The tool reads it
at a hidden prompt and saves it under your own config directory. Never
paste it into a chat, an issue, or a commit.

Check the session and your device names:

```bash
roku-smarthome status
```

## Use

One frame:

```bash
python3 snapshot.py "Front door" front-door.jpg
```

A standing stream. First run an RTSP server; mediamtx is one binary
with sane defaults:

```bash
./mediamtx &
python3 publish.py "Front door" rtsp://127.0.0.1:8554/frontdoor
```

Then open `rtsp://<host>:8554/frontdoor` in VLC, or add it to Home
Assistant as a Generic Camera. Run one publisher per camera.

The whole stack is plain Python plus a media server binary. It runs
in WSL on a Windows PC today and moves unchanged to a Raspberry Pi:
install the requirements, sign in once on the Pi, start the
publishers.

## How it works, in one paragraph

The camera's stream details live at
`GET /smarthome/api/v1/leaves/{id}/streams?leafType=device`: a TURN
server, a signaling URL, and a short-lived token. The offer exchange
is a POST to `/smarthome/api/v1/signaling` carrying the token as a
Bearer credential. The trap is CSRF: Roku's site pairs a `_csrf`
cookie with an `X-CSRF-Token` header, and the signaling POST returns
403 Forbidden until the request presents both, in a real cookie jar.
With that pairing in place the answer SDP comes back and the rest is
ordinary WebRTC. PROTOCOL.md has every step, endpoint, and message
shape we mapped.

## Known issues

- Audio is best effort. The cameras send 8 kHz audio; its timestamps
  currently fight the RTSP muxer (`Cannot rebase to zero time`), so
  the publisher logs the failure and keeps the video running. A fix
  or a PR is welcome.
- The video arrives at 640x360 on the cameras we tested, which
  appears to be what Roku's web flow negotiates.
- Everything here rides Roku's cloud: the session, the device list,
  and the TURN/signaling path. If Roku turns those servers off, this
  stops working, which is exactly why having the map written down
  matters. Local control would require the cameras' firmware, a
  different project entirely.
- The session cookie renews as it is used; if the bridge sits idle
  for a very long stretch, run `roku-smarthome login` again.

## Credits

Device control and the session handling this builds on are from the
roku-smarthome package (MIT). The WebRTC path, the CSRF finding, and
the protocol map were worked out by reading the Roku web app's own
shipped code and testing against a real account, the same method that
package used.

## License

MIT. See LICENSE.
