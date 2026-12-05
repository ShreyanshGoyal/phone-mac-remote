# Mac Remote

Control your Mac from your phone's browser: trackpad, keyboard, media keys, app switching and a live, zoomable screen view. Nothing to install on the phone, and nothing to download on the Mac beyond this repo: it is one Python file using only the standard library, plus one HTML page.

## Features

- **Trackpad:** move, tap to click, double tap, two-finger scroll and right-click, tap-then-drag, adjustable speed.
- **Remote:** an Apple TV-style d-pad, Back, Home, play/pause, next/previous, seek, fullscreen, volume and brightness. Media keys are real system keys, so they control whatever is playing.
- **Apps:** switch between running apps, launch any installed app, quit apps, Cmd+Tab switcher, Mission Control, Spotlight, sleep display, lock.
- **Keys:** a URL or search box, browser tab controls, a live keyboard, and Cmd/Opt/Ctrl/Shift.
- **Screen:** a live view of the Mac's screen. Tap to click where you touch, pinch to zoom (the Mac re-renders the zoomed area so text stays sharp), drag to pan, hold for right-click, and type from the phone.

Input goes over a WebSocket straight into CoreGraphics in-process, so the pointer keeps up with your finger.

## Requirements

- macOS on the Mac. Developed and tested on macOS 27 on Apple Silicon.
- `/usr/bin/python3` (Python 3.9 or newer). If macOS offers to install the Command Line Tools the first time you run it, accept.
- The phone and the Mac on the same network. A phone hotspot works too: connect the Mac to the phone's hotspot.

## Quick start

```bash
git clone https://github.com/ShreyanshGoyal/phone-mac-remote.git
cd phone-mac-remote
/usr/bin/python3 remote.py
```

It prints links like `http://Your-Mac.local:8765/?k=abc123`. Open one on your phone and bookmark it.

### Or build a click-to-start app

```bash
./build_app.sh
```

This puts **Mac Remote.app** on your Desktop (or pass another folder). Click it to start the remote and see the link; click it again to stop. You can also stop it from the phone (Apps tab → Stop remote).

## Permissions

macOS asks for these once, for whichever app runs the server (Terminal, or Mac Remote.app):

- **Accessibility** (System Settings → Privacy & Security → Accessibility): needed for mouse and keyboard control.
- **Screen Recording** (same place): needed only for the Screen tab.

After granting, restart the server.

## Security

- Every link carries a random 6-character PIN, stored in `~/.mac-remote-pin` so bookmarks keep working. Requests without it get a 403. Run with `--new-pin` to change it.
- Traffic is plain HTTP on your local network, not encrypted. Anyone on the same network who sees your link could control your Mac. Use it on networks you trust, such as your home Wi-Fi or your own hotspot.
- The server never runs commands through a shell, and only opens `http`/`https` URLs.

## Options

```
/usr/bin/python3 remote.py [--port 8765] [--new-pin]
```

## Limits

- It cannot type into the macOS login screen, so it cannot unlock the Mac once it is locked.
- Protected video (Netflix, for example) may show black in the screen view; the controls still work.

## Files

- `remote.py`: the server.
- `index.html`: the phone page.
- `PROTOCOL.md`: the WebSocket message format.
- `MacRemote.applescript`, `make_icon.py`, `build_app.sh`: the click-to-start app.

## License

MIT. See [LICENSE](LICENSE).
