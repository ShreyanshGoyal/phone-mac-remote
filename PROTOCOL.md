# Mac Remote — shared contract

Two files, same folder: `remote.py` (server, runs on the Mac) and `index.html` (phone page).
No third-party dependencies anywhere: Python standard library only (must run on the stock
`/usr/bin/python3`, Python 3.9), and one self-contained HTML file (inline CSS/JS, no CDNs, no fonts,
no images — the phone may have no internet).

Top priority after correctness: **input latency**. Mouse movement must feel like a real trackpad.

## Transport

- `python3 remote.py [--port 8765]` binds `0.0.0.0`. On start it generates a PIN (6 lowercase
  alphanumerics, persisted in `~/.mac-remote-pin` so bookmarks keep working; `--new-pin` regenerates)
  and prints the links: `http://<LocalHostName>.local:<port>/?k=<pin>` and one per active IPv4 address.
- `GET /?k=<pin>` → `index.html` (read once at startup, held in memory, `Cache-Control: no-store`).
- `GET /ws?k=<pin>` → WebSocket upgrade (RFC 6455, hand-rolled). Wrong/missing pin → `403` on both.
  Compare the pin with `hmac.compare_digest`.
- Every socket: `TCP_NODELAY` on. One thread per connection is fine. Guard socket writes with a lock
  (the frame-sender thread and the reader thread both write).
- Server answers WebSocket ping with pong, handles close, handles fragmented/masked client frames,
  and must never crash on a malformed message (ignore it).

## Client → server (text frames, space-separated, first token = command)

Hot path (must do zero subprocess spawns, zero allocations beyond the event itself):

| Message | Meaning |
|---|---|
| `m dx dy` | Relative mouse move, floats, in points. Server adds to current cursor position, clamps to the union of active displays. While the left button is held (see `d`), post *dragged* events instead of *moved*. |
| `p fx fy` | Absolute move: fractions 0..1 of the main display. |
| `s dx dy` | Scroll, pixel units (`kCGScrollEventUnitPixel`), ints. Positive dy = content moves down under the finger, like natural scrolling on a trackpad. |
| `c b n` | Click at current position. `b` = 0 left / 1 right. `n` = click state: 1 = single click; 2 = the *second* click of a double-click (the client sends `c b 1` for the first tap, then `c b 2`). |
| `d 1` / `d 0` | Left button down / up (for drag). |
| `k name mods` | Key tap. `name`: single char `a`-`z` `0`-`9`, or `enter esc tab space backspace delete up down left right home end pageup pagedown f1`..`f12`, or punctuation names `minus equal lbracket rbracket semicolon quote comma period slash backslash grave`. `mods`: optional string of letters `c`=Cmd `s`=Shift `o`=Option `t`=Ctrl, e.g. `k tab c`, `k w c`, `k q ct`. |
| `kd name mods` / `ku name mods` | Key down / up separately (used to hold Cmd for the Cmd+Tab switcher). |
| `t <text>` | Type the rest of the line as Unicode text (everything after the first space, verbatim, may contain spaces). Use `CGEventKeyboardSetUnicodeString`, chunked ≤ 20 UTF-16 units. |
| `md name` | System media key (real `NX_KEYTYPE_*` aux-key events, so it controls whatever is playing even in the background): `play next prev volup voldown mute brightup brightdown`. |

Not hot path (may spawn processes, but never block the reader loop — run them on a worker thread):

| Message | Meaning |
|---|---|
| `a list` | Server replies with the running-apps JSON below. |
| `a act <pid>` | Bring that app to the front. |
| `a quit <pid>` | Quit that app politely. |
| `a installed` | Server replies with the installed-apps JSON below. |
| `a launch <name>` | `open -a <name>` (name is the rest of the line). Never pass through a shell. |
| `u <text>` | Rest of line. If it looks like a URL/domain, open it (prepend `https://` when no scheme); otherwise open a web search for it. Use `open`, argument list, no shell. Only `http`/`https` schemes allowed. |
| `sys sleep` | Sleep the display. |
| `sys lock` | Lock the screen. |
| `sys quit` | Stop the server (exits cleanly, releasing held keys and buttons). |
| `v 1 [maxw [fx fy fw fh]]` / `v 0` | Start / stop the screen view, or change it while running. Optional max width in px (default 900) and a region of the main display as fractions (default the whole display), used for zoom. |
| `va` | Frame ack: the client has displayed the last frame; server may send the next. |

## Server → client

- Text frames are JSON objects, one of:
  - `{"hello":1,"ax":true|false,"sr":true|false,"host":"<name>","w":<main display width pts>,"h":<height pts>}`
    sent right after the upgrade. `ax` = Accessibility permission granted (`AXIsProcessTrusted`),
    `sr` = Screen Recording permission (`CGPreflightScreenCaptureAccess`).
  - `{"apps":[{"n":"Safari","p":123,"f":true}, ...]}` — regular (Dock-visible) running apps, `f` = frontmost.
  - `{"installed":["Safari","Music", ...]}` — sorted names of `.app` bundles in `/Applications`,
    `/System/Applications`, `/System/Applications/Utilities`, `~/Applications` (no `.app` suffix).
  - `{"vr":[fx,fy,fw,fh]}` — the region that all following screen frames show (sent before the first frame and whenever it changes).
  - `{"c":[fx,fy]}` — cursor position as fractions of the main display, sent while the screen view is on (frames do not contain the cursor).
  - `{"err":"<short message>"}` — non-fatal problem to show as a toast.
- Binary frames are JPEG images of the main display (screen view). Flow control: after sending a
  frame the server sends no further frame until it receives `va`, and never faster than ~12 fps.
  Skip sending when the capture is byte-identical to the previous one (re-check after a short sleep).

## Security rules

- Nothing is executed through a shell; no message can run an arbitrary command.
- Requests without the correct pin get nothing but a 403.
