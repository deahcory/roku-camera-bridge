# Roku Smart Home protocol notes

Everything below was mapped from the Roku Smart Home web app
(my.roku.com/smarthome) and verified against a live account on
2026-12-24. Two transports: HTTPS REST under
`https://my.roku.com/smarthome`, and a websocket at
`wss://aspen-sockets.aspen.msc.roku.com/v1/socket`.

Authentication on both is the `ks.session` cookie from a signed-in
browser session at my.roku.com/smarthome. The roku-smarthome package
handles capturing and storing it.

## REST

### Device list

`GET /api/v1/leaves`

Returns every leaf on the account: lights, plugs, cameras, and
groups. Each camera entry carries `supportedCommands` (including
`webrtc_stream`, `thumbnail`, `get_state`, `siren`, `reboot`,
`eject_storage`, `format_storage`, `camera_timelapse`, and `pan` on
the panning model), `supportedSettings` (motion and audio detection
with person/package/pet classes and smoke/CO alarm sound classes),
`firmwareVersion`, and an `externalStorage` list that is empty when
no SD card is mounted.

### Stream info

`GET /api/v1/leaves/{leafId}/streams?leafType=device`

Returns a one-element list:

```json
{
  "deviceId": "...",
  "servers": [{"url": "turn:turn.us-east-1.aspen.msc.roku.com:3478",
               "username": "...", "credential": "..."}],
  "sessionId": "...",
  "signalToken": "<short-lived, ~500 chars>",
  "signalingUrl": "https://webrtc-service.aspen.rokuapi.net/v1/signaling?session=...&token=..."
}
```

### CSRF pairing (the trap)

`GET /api/v1/csrf` returns `{"csrf": "..."}` and sets a `_csrf`
cookie. State-changing POSTs are double-submit checked: the request
must carry the `_csrf` cookie in a real cookie jar AND the matching
value in an `X-CSRF-Token` header. Sending the header with a
hand-built Cookie header string is not enough; the pairing is what
the server checks. Without it the signaling POST returns a plain
`403 Forbidden`. (A legacy misspelled twin, `/api/v1/csfr`, also
exists.)

### Signaling

`POST /api/v1/signaling`

Headers: `Authorization: Bearer {signalToken}`,
`Content-Type: application/json`, the CSRF pairing above, and an
`x-request-id`.

Body:

```json
{
  "signalingUrl": "<from stream info>",
  "remotePayload": {"action": "offer", "deviceId": "<deviceId>",
                    "sdp": "<your local SDP offer>"}
}
```

Response JSON carries `sdp`: the camera's answer. Set it as the
remote description and media flows peer to peer through the TURN
server. The web app adds sendrecv audio and video transceivers before
creating its offer; recvonly works.

## Websocket

On connect the server sends `init`, then `stream_init`, then
`leaves` (the full device list). Two request families matter here.

### Device commands

```json
{"id": "<uuid>", "type": "send_command",
 "payload": {"leafId": "...", "leafType": "device",
             "command": {"command": "thumbnail", "parameters": {}}}}
```

The reply is a bare acknowledgement,
`{"id": "<same uuid>", "type": "send_command_resp"}`. Results arrive
separately as state pushes:

```json
{"type": "leaf_state_report",
 "payload": [{"id": "<leafId>", "type": "device",
              "state": {"thumbnail": {"assetId": "...", "storedAt": "hv"}}}]}
```

So `thumbnail` asks the camera for a fresh still and reports back an
asset id. `get_state` is accepted the same way.

### Assets and recorded events

```json
{"id": "<uuid>", "type": "get_assets", "payload": {"assetIds": ["..."]}}
```

The reply has the same id and type `assets`; each asset entry carries
a `status` and, on success, `asset.signedUrl`, a ready-to-fetch URL
for the image.

Recorded event clips have a parallel request:

```json
{"id": "<uuid>", "type": "get_video",
 "payload": {"leafId": "...", "stateId": "..."}}
```

where `stateId` identifies the event in the camera's state. The web
app also downloads clips through `POST /api/v1/download-proxy` with
the CSRF header, passing the clip URL in the body.

## What is not here

The cameras expose no local stream: no RTSP, no ONVIF, and the USB
port is power only. The `webrtc_stream` command sent over the
websocket with empty parameters is acknowledged and otherwise
ignored; the working stream path is the HTTPS signaling exchange
above, not the socket command. Video through the web flow negotiates
at 640x360 on the cameras tested.
