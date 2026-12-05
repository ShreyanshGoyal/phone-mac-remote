#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""Mac Remote server. Python 3.9 stdlib only. See PROTOCOL.md for the contract.

Usage: /usr/bin/python3 remote.py [--port 8765] [--new-pin]
"""
import argparse
import base64
import ctypes
import hashlib
import hmac
import json
import os
import re
import secrets
import signal
import socket
import string
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from ctypes import (c_void_p, c_uint32, c_int32, c_int64, c_uint64, c_uint16, c_double,
                    c_bool, c_size_t, c_long, c_ulong, c_int, c_short, c_char_p,
                    byref, addressof)

HERE = os.path.dirname(os.path.abspath(__file__))
GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_FRAME = 4 * 1024 * 1024

# ---------------------------------------------------------------------------
# ctypes / CoreGraphics setup (done once at import)
# ---------------------------------------------------------------------------


class CGPoint(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double)]


class CGSize(ctypes.Structure):
    _fields_ = [("width", c_double), ("height", c_double)]


class CGRect(ctypes.Structure):
    _fields_ = [("origin", CGPoint), ("size", CGSize)]


_FW = "/System/Library/Frameworks/%s.framework/%s"
cg = ctypes.CDLL(_FW % ("CoreGraphics", "CoreGraphics"))
cf = ctypes.CDLL(_FW % ("CoreFoundation", "CoreFoundation"))
appsvc = ctypes.CDLL(_FW % ("ApplicationServices", "ApplicationServices"))
imageio = ctypes.CDLL(_FW % ("ImageIO", "ImageIO"))
objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
try:
    ctypes.CDLL(_FW % ("AppKit", "AppKit"))
except OSError:
    pass


def _proto(lib, name, restype, argtypes):
    try:
        f = getattr(lib, name)
    except AttributeError:
        return None
    f.restype = restype
    f.argtypes = argtypes
    return f


CGEventSourceCreate = _proto(cg, "CGEventSourceCreate", c_void_p, [c_int32])
CGEventCreate = _proto(cg, "CGEventCreate", c_void_p, [c_void_p])
CGEventGetLocation = _proto(cg, "CGEventGetLocation", CGPoint, [c_void_p])
CGEventCreateMouseEvent = _proto(cg, "CGEventCreateMouseEvent", c_void_p,
                                 [c_void_p, c_uint32, CGPoint, c_uint32])
CGEventCreateKeyboardEvent = _proto(cg, "CGEventCreateKeyboardEvent", c_void_p,
                                    [c_void_p, c_uint16, c_bool])
CGEventCreateScrollWheelEvent2 = _proto(
    cg, "CGEventCreateScrollWheelEvent2", c_void_p,
    [c_void_p, c_uint32, c_uint32, c_int32, c_int32, c_int32])
CGEventSetFlags = _proto(cg, "CGEventSetFlags", None, [c_void_p, c_uint64])
CGEventSetIntegerValueField = _proto(cg, "CGEventSetIntegerValueField", None,
                                     [c_void_p, c_uint32, c_int64])
CGEventKeyboardSetUnicodeString = _proto(
    cg, "CGEventKeyboardSetUnicodeString", None,
    [c_void_p, c_ulong, c_void_p])
CGEventPost = _proto(cg, "CGEventPost", None, [c_uint32, c_void_p])
CGMainDisplayID = _proto(cg, "CGMainDisplayID", c_uint32, [])
CGDisplayBounds = _proto(cg, "CGDisplayBounds", CGRect, [c_uint32])
CGGetActiveDisplayList = _proto(cg, "CGGetActiveDisplayList", c_int32,
                                [c_uint32, c_void_p, c_void_p])
CGPreflightScreenCaptureAccess = _proto(cg, "CGPreflightScreenCaptureAccess",
                                        c_bool, [])
CGDisplayCreateImage = _proto(cg, "CGDisplayCreateImage", c_void_p, [c_uint32])
CGImageGetWidth = _proto(cg, "CGImageGetWidth", c_size_t, [c_void_p])
CGImageGetHeight = _proto(cg, "CGImageGetHeight", c_size_t, [c_void_p])
CGImageRelease = _proto(cg, "CGImageRelease", None, [c_void_p])
CGColorSpaceCreateDeviceRGB = _proto(cg, "CGColorSpaceCreateDeviceRGB",
                                     c_void_p, [])
CGColorSpaceRelease = _proto(cg, "CGColorSpaceRelease", None, [c_void_p])
CGBitmapContextCreate = _proto(
    cg, "CGBitmapContextCreate", c_void_p,
    [c_void_p, c_size_t, c_size_t, c_size_t, c_size_t, c_void_p, c_uint32])
CGContextRelease = _proto(cg, "CGContextRelease", None, [c_void_p])
CGContextSetInterpolationQuality = _proto(
    cg, "CGContextSetInterpolationQuality", None, [c_void_p, c_int32])
CGContextDrawImage = _proto(cg, "CGContextDrawImage", None,
                            [c_void_p, CGRect, c_void_p])
CGBitmapContextCreateImage = _proto(cg, "CGBitmapContextCreateImage", c_void_p,
                                    [c_void_p])

CFRelease = _proto(cf, "CFRelease", None, [c_void_p])
CFStringCreateWithCString = _proto(cf, "CFStringCreateWithCString", c_void_p,
                                   [c_void_p, c_char_p, c_uint32])
CFNumberCreate = _proto(cf, "CFNumberCreate", c_void_p,
                        [c_void_p, c_int32, c_void_p])
CFDictionaryCreate = _proto(
    cf, "CFDictionaryCreate", c_void_p,
    [c_void_p, c_void_p, c_void_p, c_long, c_void_p, c_void_p])
CFDataCreateMutable = _proto(cf, "CFDataCreateMutable", c_void_p,
                             [c_void_p, c_long])
CFDataGetLength = _proto(cf, "CFDataGetLength", c_long, [c_void_p])
CFDataGetBytePtr = _proto(cf, "CFDataGetBytePtr", c_void_p, [c_void_p])
CFRunLoopRunInMode = _proto(cf, "CFRunLoopRunInMode", c_int32,
                            [c_void_p, c_double, c_bool])

CGImageDestinationCreateWithData = _proto(
    imageio, "CGImageDestinationCreateWithData", c_void_p,
    [c_void_p, c_void_p, c_size_t, c_void_p])
CGImageDestinationAddImage = _proto(imageio, "CGImageDestinationAddImage",
                                    None, [c_void_p, c_void_p, c_void_p])
CGImageDestinationFinalize = _proto(imageio, "CGImageDestinationFinalize",
                                    c_bool, [c_void_p])

AXIsProcessTrusted = _proto(appsvc, "AXIsProcessTrusted", c_bool, [])

# objc runtime
objc.objc_getClass.restype = c_void_p
objc.objc_getClass.argtypes = [c_char_p]
objc.sel_registerName.restype = c_void_p
objc.sel_registerName.argtypes = [c_char_p]
objc.objc_autoreleasePoolPush.restype = c_void_p
objc.objc_autoreleasePoolPush.argtypes = []
objc.objc_autoreleasePoolPop.restype = None
objc.objc_autoreleasePoolPop.argtypes = [c_void_p]


def _msg(restype, *argtypes):
    """A separately-typed objc_msgSend function object per signature."""
    return ctypes.CFUNCTYPE(restype, c_void_p, c_void_p, *argtypes)(
        ("objc_msgSend", objc))


m_id = _msg(c_void_p)
m_id_ul = _msg(c_void_p, c_ulong)
m_id_int = _msg(c_void_p, c_int)
m_long = _msg(c_long)
m_ul = _msg(c_ulong)
m_int = _msg(c_int)
m_bool = _msg(c_bool)
m_bool_ul = _msg(c_bool, c_ulong)
m_cstr = _msg(c_char_p)
m_nsevent = _msg(c_void_p, c_ulong, CGPoint, c_ulong, c_double, c_long,
                 c_void_p, c_short, c_long, c_long)

_sels = {}


def sel(name):
    s = _sels.get(name)
    if s is None:
        s = objc.sel_registerName(name.encode())
        _sels[name] = s
    return s


def cls(name):
    return objc.objc_getClass(name.encode())


class Pool(object):
    def __enter__(self):
        self.p = objc.objc_autoreleasePoolPush()
        return self

    def __exit__(self, *a):
        objc.objc_autoreleasePoolPop(self.p)
        return False


SRC = CGEventSourceCreate(1)  # kCGEventSourceStateHIDSystemState
_post = CGEventPost
_release = CFRelease

# ---------------------------------------------------------------------------
# Input state and event posting
# ---------------------------------------------------------------------------

F_CMD, F_SHIFT, F_OPT, F_CTRL = 0x100000, 0x20000, 0x80000, 0x40000
MODMAP = {"c": F_CMD, "s": F_SHIFT, "o": F_OPT, "t": F_CTRL}
_mods_cache = {}


def mods_to_flags(s):
    f = _mods_cache.get(s)
    if f is None:
        f = 0
        for ch in s:
            f |= MODMAP.get(ch, 0)
        _mods_cache[s] = f
    return f


KEYS = {
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8,
    "v": 9, "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17,
    "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "9": 25, "7": 26,
    "8": 28, "0": 29, "o": 31, "u": 32, "i": 34, "p": 35, "l": 37, "j": 38,
    "k": 40, "n": 45, "m": 46,
    "equal": 24, "minus": 27, "rbracket": 30, "lbracket": 33, "quote": 39,
    "semicolon": 41, "backslash": 42, "comma": 43, "slash": 44, "period": 47,
    "grave": 50,
    "enter": 36, "tab": 48, "space": 49, "backspace": 51, "esc": 53,
    "delete": 117, "home": 115, "end": 119, "pageup": 116, "pagedown": 121,
    "left": 123, "right": 124, "down": 125, "up": 126,
    "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98,
    "f8": 100, "f9": 101, "f10": 109, "f11": 103, "f12": 111,
    # extension: modifier-only names for held modifiers
    "cmd": 55, "shift": 56, "opt": 58, "ctrl": 59,
    # raw punctuation convenience
    "=": 24, "-": 27, "]": 30, "[": 33, "'": 39, ";": 41, "\\": 42, ",": 43,
    "/": 44, ".": 47, "`": 50,
}
MOD_NAMES = {"cmd": F_CMD, "shift": F_SHIFT, "opt": F_OPT, "ctrl": F_CTRL}

# mouse state
px = py = 0.0
last_move = 0.0
left_down = False
drag_owner = None
held_flags = 0
bounds = (0.0, 0.0, 1.0, 1.0)  # minx, miny, maxx, maxy


def refresh_bounds():
    global bounds
    try:
        arr = (c_uint32 * 16)()
        cnt = c_uint32(0)
        CGGetActiveDisplayList(16, arr, byref(cnt))
        x0 = y0 = 1e12
        x1 = y1 = -1e12
        for i in range(cnt.value):
            r = CGDisplayBounds(arr[i])
            x0 = min(x0, r.origin.x)
            y0 = min(y0, r.origin.y)
            x1 = max(x1, r.origin.x + r.size.width)
            y1 = max(y1, r.origin.y + r.size.height)
        if x1 > x0 and y1 > y0:
            bounds = (x0, y0, x1, y1)
    except Exception:
        pass


def main_bounds():
    r = CGDisplayBounds(CGMainDisplayID())
    return r.origin.x, r.origin.y, r.size.width, r.size.height


def resync():
    global px, py
    ev = CGEventCreate(None)
    if ev:
        p = CGEventGetLocation(ev)
        px, py = p.x, p.y
        _release(ev)
    refresh_bounds()


def _clamp(x, y):
    b = bounds
    if x < b[0]:
        x = b[0]
    elif x > b[2] - 1:
        x = b[2] - 1
    if y < b[1]:
        y = b[1]
    elif y > b[3] - 1:
        y = b[3] - 1
    return x, y


def _post_mouse(et, x, y, button, dx=0, dy=0, state=0):
    ev = CGEventCreateMouseEvent(SRC, et, CGPoint(x, y), button)
    if not ev:
        return
    if dx or dy:
        CGEventSetIntegerValueField(ev, 4, int(dx))
        CGEventSetIntegerValueField(ev, 5, int(dy))
    if state:
        CGEventSetIntegerValueField(ev, 1, state)  # kCGMouseEventClickState
    _post(0, ev)
    _release(ev)


def mouse_move(dx, dy):
    global px, py, last_move
    now = time.monotonic()
    if now - last_move > 0.5:
        resync()
    x, y = _clamp(px + dx, py + dy)
    px, py = x, y
    last_move = now
    _post_mouse(6 if left_down else 5, x, y, 0, dx, dy)


def mouse_abs(fx, fy):
    global px, py, last_move
    ox, oy, w, h = main_bounds()
    x, y = _clamp(ox + fx * w, oy + fy * h)
    px, py = x, y
    last_move = time.monotonic()
    _post_mouse(6 if left_down else 5, x, y, 0)


def _cur():
    if time.monotonic() - last_move > 0.5:
        resync()
    return px, py


def mouse_click(button, n):
    x, y = _cur()
    if button == 1:
        d, u, b = 3, 4, 1
    else:
        d, u, b = 1, 2, 0
    st = 2 if n >= 2 else 1
    _post_mouse(d, x, y, b, state=st)
    _post_mouse(u, x, y, b, state=st)


def cursor_frac():
    """Cursor position as fractions of the main display (for the screen view)."""
    ev = CGEventCreate(None)
    if not ev:
        return None
    p = CGEventGetLocation(ev)
    _release(ev)
    ox, oy, w, h = main_bounds()
    if w <= 0 or h <= 0:
        return None
    return (round((p.x - ox) / w, 4), round((p.y - oy) / h, 4))


def mouse_button(conn, down):
    global left_down, drag_owner
    x, y = _cur()
    if down:
        left_down = True
        drag_owner = conn
        _post_mouse(1, x, y, 0, state=1)
    else:
        left_down = False
        drag_owner = None
        _post_mouse(2, x, y, 0, state=1)


def scroll(dx, dy):
    ev = CGEventCreateScrollWheelEvent2(SRC, 0, 2, int(dy), int(dx), 0)
    if ev:
        _post(0, ev)
        _release(ev)


def key_event(code, down, flags):
    ev = CGEventCreateKeyboardEvent(SRC, code, down)
    if ev:
        CGEventSetFlags(ev, flags)
        _post(0, ev)
        _release(ev)


def key_tap(code, flags):
    key_event(code, True, flags)
    key_event(code, False, flags)


def type_text(text):
    flags = held_flags
    buf = []
    units = 0

    def flush():
        n = len(buf)
        if not n:
            return
        arr = (c_uint16 * n)(*buf)
        for down in (True, False):
            ev = CGEventCreateKeyboardEvent(SRC, 0, down)
            if ev:
                CGEventSetFlags(ev, flags)
                CGEventKeyboardSetUnicodeString(ev, n, arr)
                _post(0, ev)
                _release(ev)
        del buf[:]

    for ch in text:
        if ch == "\n" or ch == "\r":
            flush()
            units = 0
            key_tap(36, flags)
            continue
        if ch == "\t":
            flush()
            units = 0
            key_tap(48, flags)
            continue
        o = ord(ch)
        if o > 0xFFFF:
            o -= 0x10000
            u = [0xD800 + (o >> 10), 0xDC00 + (o & 0x3FF)]
        else:
            u = [o]
        if units + len(u) > 20:
            flush()
            units = 0
        buf.extend(u)
        units += len(u)
    flush()


MEDIA = {"play": 16, "next": 17, "prev": 18, "volup": 0, "voldown": 1,
         "mute": 7, "brightup": 2, "brightdown": 3}
_NSEvent = None


def media_key(name):
    global _NSEvent
    k = MEDIA.get(name)
    if k is None:
        return
    if _NSEvent is None:
        _NSEvent = cls("NSEvent")
    with Pool():
        for down in (True, False):
            st = 0xa if down else 0xb
            ev = m_nsevent(_NSEvent, sel("otherEventWithType:location:modifierFlags:"
                                         "timestamp:windowNumber:context:subtype:"
                                         "data1:data2:"),
                           14, CGPoint(0.0, 0.0), st << 8, 0.0, 0, None, 8,
                           (k << 16) | (st << 8), -1)
            if ev:
                cgev = m_id(ev, sel("CGEvent"))
                if cgev:
                    _post(0, cgev)


# ---------------------------------------------------------------------------
# Running / installed apps
# ---------------------------------------------------------------------------

_NSWorkspace = None


def _ws():
    global _NSWorkspace
    if _NSWorkspace is None:
        _NSWorkspace = cls("NSWorkspace")
    return m_id(_NSWorkspace, sel("sharedWorkspace"))


def _frontmost_pid(ws):
    fa = m_id(ws, sel("frontmostApplication"))
    return m_int(fa, sel("processIdentifier")) if fa else -1


def _regular_apps():
    """Returns list of (obj, pid, name). Call inside a Pool."""
    ws = _ws()
    arr = m_id(ws, sel("runningApplications"))
    out = []
    if not arr:
        return out
    n = m_ul(arr, sel("count"))
    for i in range(n):
        a = m_id_ul(arr, sel("objectAtIndex:"), i)
        if not a:
            continue
        if m_long(a, sel("activationPolicy")) != 0:
            continue
        pid = m_int(a, sel("processIdentifier"))
        nm = m_id(a, sel("localizedName"))
        name = ""
        if nm:
            s = m_cstr(nm, sel("UTF8String"))
            if s:
                name = s.decode("utf-8", "replace")
        out.append((a, pid, name))
    return out


def apps_list():
    with Pool():
        ws = _ws()
        fp = _frontmost_pid(ws)
        return [{"n": name, "p": pid, "f": pid == fp}
                for (_a, pid, name) in _regular_apps()]


def app_activate(pid):
    with Pool():
        target = None
        for (a, p, _n) in _regular_apps():
            if p == pid:
                target = a
                break
        if target is None:
            return "app not found"
        ok = m_bool_ul(target, sel("activateWithOptions:"), 3)
        time.sleep(0.25)
        ws = _ws()
        if ok and _frontmost_pid(ws) == pid:
            return None
        # Fallback: ask LaunchServices to open the bundle (brings it forward).
        url = m_id(target, sel("bundleURL"))
        path = None
        if url:
            ns = m_id(url, sel("path"))
            if ns:
                s = m_cstr(ns, sel("UTF8String"))
                if s:
                    path = s.decode("utf-8", "replace")
        if path:
            subprocess.run(["open", path], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10)
            return None
        return "could not activate"


def app_quit(pid):
    with Pool():
        for (a, p, _n) in _regular_apps():
            if p == pid:
                m_bool(a, sel("terminate"))
                return None
    return "app not found"


def installed_apps():
    dirs = ["/Applications", "/System/Applications",
            "/System/Applications/Utilities",
            os.path.expanduser("~/Applications")]
    names = set()
    for d in dirs:
        try:
            for f in os.listdir(d):
                if f.endswith(".app"):
                    names.add(f[:-4])
        except OSError:
            pass
    return sorted(names, key=lambda s: s.lower())


# ---------------------------------------------------------------------------
# Screen capture
# ---------------------------------------------------------------------------

_cfstr_jpeg = None
_props = None


def _init_imageio():
    global _cfstr_jpeg, _props
    if _props is not None:
        return
    _cfstr_jpeg = CFStringCreateWithCString(None, b"public.jpeg", 0x08000100)
    key = c_void_p.in_dll(imageio, "kCGImageDestinationLossyCompressionQuality").value
    q = c_double(0.5)
    num = CFNumberCreate(None, 6, byref(q))  # kCFNumberFloat64Type
    kcb = (ctypes.c_byte * 1).in_dll(cf, "kCFTypeDictionaryKeyCallBacks")
    vcb = (ctypes.c_byte * 1).in_dll(cf, "kCFTypeDictionaryValueCallBacks")
    keys = (c_void_p * 1)(key)
    vals = (c_void_p * 1)(num)
    _props = CFDictionaryCreate(None, keys, vals, 1, addressof(kcb), addressof(vcb))


class CGCapturer(object):
    def __init__(self):
        _init_imageio()
        self.ctx = None
        self.size = None
        self.cs = CGColorSpaceCreateDeviceRGB()

    regions = True

    def grab(self, maxw, reg=(0.0, 0.0, 1.0, 1.0)):
        img = CGDisplayCreateImage(CGMainDisplayID())
        if not img:
            return None
        out = None
        try:
            w = CGImageGetWidth(img)
            h = CGImageGetHeight(img)
            if not w or not h:
                return None
            rx, ry, rw, rh = reg
            sw, sh = w * rw, h * rh  # source pixels covered by the region
            tw = max(1, min(int(maxw), int(round(sw))))
            th = max(1, int(round(sh * tw / sw)))
            sc = tw / sw
            if self.size != (tw, th):
                if self.ctx:
                    CGContextRelease(self.ctx)
                # 8198 = kCGImageAlphaNoneSkipFirst | kCGBitmapByteOrder32Little
                self.ctx = CGBitmapContextCreate(None, tw, th, 8, 0, self.cs, 8198)
                self.size = (tw, th)
                if not self.ctx:
                    self.size = None
                    return None
            CGContextSetInterpolationQuality(self.ctx, 2)
            # Draw the whole display scaled and shifted so only the region lands in
            # the bitmap (CG origin is bottom-left).
            CGContextDrawImage(self.ctx, CGRect(
                CGPoint(-rx * w * sc, -(1.0 - ry - rh) * h * sc),
                CGSize(w * sc, h * sc)), img)
            out = CGBitmapContextCreateImage(self.ctx)
            if not out:
                return None
            data = CFDataCreateMutable(None, 0)
            dest = CGImageDestinationCreateWithData(data, _cfstr_jpeg, 1, None)
            try:
                if not dest:
                    return None
                CGImageDestinationAddImage(dest, out, _props)
                if not CGImageDestinationFinalize(dest):
                    return None
                n = CFDataGetLength(data)
                if n <= 0:
                    return None
                return ctypes.string_at(CFDataGetBytePtr(data), n)
            finally:
                if dest:
                    CFRelease(dest)
                CFRelease(data)
        finally:
            if out:
                CGImageRelease(out)
            CGImageRelease(img)

    def close(self):
        if self.ctx:
            CGContextRelease(self.ctx)
            self.ctx = None
        if self.cs:
            CGColorSpaceRelease(self.cs)
            self.cs = None


class ShellCapturer(object):
    regions = False

    def grab(self, maxw, reg=None):
        fd, path = tempfile.mkstemp(suffix=".jpg", prefix="mr-")
        os.close(fd)
        path2 = path + ".s.jpg"
        try:
            r = subprocess.run(["/usr/sbin/screencapture", "-x", "-t", "jpg", "-m", path],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=10)
            if r.returncode != 0 or not os.path.getsize(path):
                return None
            r = subprocess.run(["/usr/bin/sips", "-Z", str(int(maxw)), "-s", "format", "jpeg",
                                "-s", "formatOptions", "50", path, "--out", path2],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                               timeout=10)
            src = path2 if r.returncode == 0 and os.path.exists(path2) else path
            with open(src, "rb") as f:
                return f.read()
        except Exception:
            return None
        finally:
            for p in (path, path2):
                try:
                    os.unlink(p)
                except OSError:
                    pass

    def close(self):
        pass


CAPTURE_METHOD = None  # "cg" | "screencapture" | None
CAPTURE_MS = None


def detect_capture():
    global CAPTURE_METHOD, CAPTURE_MS
    if CGDisplayCreateImage is not None:
        try:
            c = CGCapturer()
            t = time.time()
            d = c.grab(900)
            d2 = c.grab(900)
            dt = (time.time() - t) / 2.0
            c.close()
            if d and d2 and d[:2] == b"\xff\xd8":
                CAPTURE_METHOD, CAPTURE_MS = "cg", dt * 1000
                return
        except Exception:
            pass
    if os.path.exists("/usr/sbin/screencapture"):
        t = time.time()
        d = ShellCapturer().grab(900)
        if d and d[:2] == b"\xff\xd8":
            CAPTURE_METHOD, CAPTURE_MS = "screencapture", (time.time() - t) * 1000


def make_capturer():
    if CAPTURE_METHOD == "cg":
        return CGCapturer()
    if CAPTURE_METHOD == "screencapture":
        return ShellCapturer()
    return None


# ---------------------------------------------------------------------------
# WebSocket connection
# ---------------------------------------------------------------------------

PIN = ""
INDEX = None
INDEX_PLACEHOLDER = (b"<!doctype html><meta charset=utf-8><title>Mac Remote</title>"
                     b"<p>index.html not found next to remote.py</p>")
CLIENTS = set()
CLIENTS_LOCK = threading.Lock()
HOSTNAME = "mac"


def load_index():
    global INDEX
    try:
        with open(os.path.join(HERE, "index.html"), "rb") as f:
            INDEX = f.read()
    except OSError:
        INDEX = None


class Conn(object):
    def __init__(self, sock):
        self.sock = sock
        self.wlock = threading.Lock()
        self.closed = False
        self.ack = threading.Event()
        self.ack.set()
        self.view_on = False
        self.view_w = 900
        self.view_reg = (0.0, 0.0, 1.0, 1.0)
        self.view_thread = None
        self.held = 0  # modifier bits this connection holds down

    def _send(self, opcode, payload):
        n = len(payload)
        if n < 126:
            hdr = bytes((0x80 | opcode, n))
        elif n < 65536:
            hdr = struct.pack("!BBH", 0x80 | opcode, 126, n)
        else:
            hdr = struct.pack("!BBQ", 0x80 | opcode, 127, n)
        try:
            with self.wlock:
                if self.closed:
                    return False
                self.sock.sendall(hdr + payload)
            return True
        except Exception:
            self.close()
            return False

    def send_text(self, s):
        return self._send(1, s.encode("utf-8"))

    def send_json(self, obj):
        return self.send_text(json.dumps(obj, separators=(",", ":")))

    def send_bin(self, b):
        return self._send(2, b)

    def err(self, msg):
        self.send_json({"err": msg})

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.view_on = False
        try:
            self.sock.close()
        except Exception:
            pass

    # screen view -----------------------------------------------------
    def start_view(self, maxw, reg=(0.0, 0.0, 1.0, 1.0)):
        self.view_w = maxw
        self.view_reg = reg
        if self.view_on:
            return
        if CAPTURE_METHOD is None:
            self.err("screen capture unavailable")
            return
        self.view_on = True
        self.ack.set()
        t = threading.Thread(target=self._view_loop, daemon=True)
        self.view_thread = t
        t.start()

    def stop_view(self):
        self.view_on = False

    def _view_loop(self):
        cap = None
        try:
            cap = make_capturer()
            prev = None
            last = 0.0
            fails = 0
            sent_reg = None
            sent_cur = None
            full = (0.0, 0.0, 1.0, 1.0)
            while self.view_on and not self.closed:
                if not self.ack.wait(0.5):
                    continue
                dt = time.time() - last
                if dt < 1.0 / 12:
                    time.sleep(1.0 / 12 - dt)
                reg = self.view_reg if cap.regions else full
                try:
                    cur = cursor_frac()
                    if cur and cur != sent_cur:
                        sent_cur = cur
                        self.send_json({"c": cur})
                except Exception:
                    pass
                try:
                    jpg = cap.grab(self.view_w, reg)
                except Exception:
                    jpg = None
                if not jpg:
                    fails += 1
                    if fails == 1:
                        self.err("capture failed")
                    time.sleep(1.0)
                    continue
                fails = 0
                if jpg == prev and reg == sent_reg:
                    last = time.time()
                    time.sleep(0.1)
                    continue
                if reg != sent_reg:
                    sent_reg = reg
                    self.send_json({"vr": reg})
                self.ack.clear()
                if not self.send_bin(jpg):
                    break
                prev = jpg
                last = time.time()
        except Exception:
            pass
        finally:
            if cap:
                try:
                    cap.close()
                except Exception:
                    pass

    # cleanup -----------------------------------------------------------
    def release_inputs(self):
        global held_flags, left_down, drag_owner
        try:
            if drag_owner is self and left_down:
                mouse_button(self, False)
            if self.held:
                for name, bit in MOD_NAMES.items():
                    if self.held & bit and held_flags & bit:
                        held_flags &= ~bit
                        key_event(KEYS[name], False, held_flags)
                self.held = 0
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Command handlers: fn(conn, rest)
# ---------------------------------------------------------------------------

def h_m(conn, rest):
    a, b = rest.split()[:2]
    mouse_move(float(a), float(b))


def h_p(conn, rest):
    a, b = rest.split()[:2]
    mouse_abs(min(1.0, max(0.0, float(a))), min(1.0, max(0.0, float(b))))


def h_s(conn, rest):
    a, b = rest.split()[:2]
    scroll(int(float(a)), int(float(b)))


def h_c(conn, rest):
    p = rest.split()
    mouse_click(int(p[0]), int(p[1]) if len(p) > 1 else 1)


def h_d(conn, rest):
    mouse_button(conn, rest.strip() == "1")


def _keyname(p):
    name = p[0]
    extra = 0
    if name not in KEYS:
        low = name.lower()
        if len(name) == 1 and low in KEYS:
            if name != low:
                extra = F_SHIFT
            name = low
        else:
            name = low
    code = KEYS.get(name)
    return name, code, extra


def h_k(conn, rest):
    p = rest.split(" ")
    name, code, extra = _keyname(p)
    if code is None:
        return
    flags = (mods_to_flags(p[1]) if len(p) > 1 else 0) | held_flags | extra
    key_tap(code, flags)


def h_kd(conn, rest):
    global held_flags
    p = rest.split(" ")
    name, code, extra = _keyname(p)
    if code is None:
        return
    bit = MOD_NAMES.get(name)
    if bit:
        held_flags |= bit
        conn.held |= bit
        key_event(code, True, held_flags)
    else:
        flags = (mods_to_flags(p[1]) if len(p) > 1 else 0) | held_flags | extra
        key_event(code, True, flags)


def h_ku(conn, rest):
    global held_flags
    p = rest.split(" ")
    name, code, extra = _keyname(p)
    if code is None:
        return
    bit = MOD_NAMES.get(name)
    if bit:
        held_flags &= ~bit
        conn.held &= ~bit
        key_event(code, False, held_flags)
    else:
        flags = (mods_to_flags(p[1]) if len(p) > 1 else 0) | held_flags | extra
        key_event(code, False, flags)


def h_t(conn, rest):
    if rest:
        type_text(rest)


def h_md(conn, rest):
    media_key(rest.strip())


def run_async(conn, fn):
    def w():
        try:
            fn()
        except Exception as e:
            conn.err("error: %s" % (str(e)[:80],))
    threading.Thread(target=w, daemon=True).start()


def _run_open(conn, args, what):
    try:
        r = subprocess.run(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                           timeout=15)
        if r.returncode != 0:
            conn.err("%s failed" % what)
    except Exception:
        conn.err("%s failed" % what)


def h_a(conn, rest):
    sub, _, arg = rest.partition(" ")
    arg = arg.strip()
    if sub == "list":
        run_async(conn, lambda: conn.send_json({"apps": apps_list()}))
    elif sub == "installed":
        run_async(conn, lambda: conn.send_json({"installed": installed_apps()}))
    elif sub == "act":
        pid = int(arg)

        def f():
            e = app_activate(pid)
            if e:
                conn.err(e)
        run_async(conn, f)
    elif sub == "quit":
        pid = int(arg)

        def f():
            e = app_quit(pid)
            if e:
                conn.err(e)
        run_async(conn, f)
    elif sub == "launch":
        name = rest[len("launch"):].strip()
        if not name or "/" in name or "\x00" in name or len(name) > 200:
            conn.err("bad app name")
            return
        run_async(conn, lambda: _run_open(conn, ["open", "-a", name], "launch"))


_DOMAIN_RE = re.compile(r"^(localhost|(?:[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?\.)+[A-Za-z]{2,}"
                        r"|\d{1,3}(?:\.\d{1,3}){3})(?::\d{1,5})?(?:[/?#]\S*)?$")


def url_from_text(text):
    text = text.strip()
    if not text:
        return None
    m = re.match(r"^([A-Za-z][A-Za-z0-9+.-]*):", text)
    if m and (text[m.end():m.end() + 2] == "//"):
        sc = m.group(1).lower()
        if sc not in ("http", "https"):
            return False
        return text
    if _DOMAIN_RE.match(text):
        return "https://" + text
    return "https://www.google.com/search?q=" + urllib.parse.quote_plus(text)


def h_u(conn, rest):
    u = url_from_text(rest)
    if u is None:
        return
    if u is False:
        conn.err("only http/https allowed")
        return
    if "\x00" in u or len(u) > 4000:
        return
    run_async(conn, lambda: _run_open(conn, ["open", u], "open url"))


def h_sys(conn, rest):
    r = rest.strip()
    if r == "lock":
        fl = F_CTRL | F_CMD
        key_tap(KEYS["q"], fl)
    elif r == "quit":
        os.kill(os.getpid(), signal.SIGTERM)
    elif r == "sleep":
        run_async(conn, lambda: _run_open(conn, ["pmset", "displaysleepnow"], "sleep"))


def h_v(conn, rest):
    p = rest.split()
    if p and p[0] == "1":
        w = 900
        reg = (0.0, 0.0, 1.0, 1.0)
        try:
            if len(p) > 1:
                w = max(160, min(3840, int(float(p[1]))))
            if len(p) > 5:
                x, y, rw, rh = [float(v) for v in p[2:6]]
                if x == x and y == y and rw == rw and rh == rh:
                    rw = min(1.0, max(0.02, rw))
                    rh = min(1.0, max(0.02, rh))
                    x = min(1.0 - rw, max(0.0, x))
                    y = min(1.0 - rh, max(0.0, y))
                    reg = (x, y, rw, rh)
        except ValueError:
            pass
        conn.start_view(w, reg)
    else:
        conn.stop_view()


def h_va(conn, rest):
    conn.ack.set()


HANDLERS = {
    "m": h_m, "p": h_p, "s": h_s, "c": h_c, "d": h_d, "k": h_k, "kd": h_kd,
    "ku": h_ku, "t": h_t, "md": h_md, "a": h_a, "u": h_u, "sys": h_sys,
    "v": h_v, "va": h_va,
}


def dispatch(conn, msg):
    i = msg.find(" ")
    if i < 0:
        cmd, rest = msg, ""
    else:
        cmd, rest = msg[:i], msg[i + 1:]
    h = HANDLERS.get(cmd)
    if h is not None:
        try:
            h(conn, rest)
        except Exception:
            pass


def process_batch(conn, msgs):
    """Process messages; consecutive 'm' messages are coalesced into one event."""
    pdx = pdy = 0.0
    pending = False
    for msg in msgs:
        if msg.startswith("m "):
            try:
                a, b = msg[2:].split()[:2]
                pdx += float(a)
                pdy += float(b)
                pending = True
            except Exception:
                pass
            continue
        if pending:
            try:
                mouse_move(pdx, pdy)
            except Exception:
                pass
            pdx = pdy = 0.0
            pending = False
        dispatch(conn, msg)
    if pending:
        try:
            mouse_move(pdx, pdy)
        except Exception:
            pass


def unmask(data, key):
    n = len(data)
    if not n:
        return b""
    k = (key * (n // 4 + 1))[:n]
    return (int.from_bytes(data, "big") ^ int.from_bytes(k, "big")).to_bytes(n, "big")


def ws_loop(conn, buf):
    sock = conn.sock
    frag = None
    while not conn.closed:
        msgs = []
        pos = 0
        blen = len(buf)
        while True:
            if blen - pos < 2:
                break
            b0 = buf[pos]
            b1 = buf[pos + 1]
            op = b0 & 0x0F
            fin = b0 & 0x80
            masked = b1 & 0x80
            ln = b1 & 0x7F
            hp = pos + 2
            if ln == 126:
                if blen - hp < 2:
                    break
                ln = (buf[hp] << 8) | buf[hp + 1]
                hp += 2
            elif ln == 127:
                if blen - hp < 8:
                    break
                ln = struct.unpack_from("!Q", buf, hp)[0]
                hp += 8
            if ln > MAX_FRAME:
                return
            if masked:
                if blen - hp < 4 + ln:
                    break
                key = bytes(buf[hp:hp + 4])
                hp += 4
                payload = unmask(bytes(buf[hp:hp + ln]), key)
            else:
                if blen - hp < ln:
                    break
                payload = bytes(buf[hp:hp + ln])
            pos = hp + ln
            if op == 1:
                if fin:
                    msgs.append(payload)
                else:
                    frag = bytearray(payload)
            elif op == 0:
                if frag is not None:
                    frag += payload
                    if len(frag) > MAX_FRAME:
                        return
                    if fin:
                        msgs.append(bytes(frag))
                        frag = None
            elif op == 8:
                conn._send(8, payload[:2])
                return
            elif op == 9:
                conn._send(10, payload[:125])
            # 2 (binary) and 10 (pong) ignored
        if pos:
            del buf[:pos]
        if msgs:
            process_batch(conn, [m.decode("utf-8", "replace") for m in msgs])
        try:
            data = sock.recv(65536)
        except Exception:
            return
        if not data:
            return
        buf += data


def read_http_request(sock):
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(4096)
        if not chunk:
            return None, None
        data += chunk
        if len(data) > 16384:
            return None, None
    head, _, rest = data.partition(b"\r\n\r\n")
    return head, rest


def http_reply(sock, code, reason, body=b"", ctype="text/plain", extra=""):
    hdr = ("HTTP/1.1 %d %s\r\nContent-Type: %s\r\nContent-Length: %d\r\n"
           "Cache-Control: no-store\r\nConnection: close\r\n%s\r\n"
           % (code, reason, ctype, len(body), extra)).encode()
    try:
        sock.sendall(hdr + body)
    except Exception:
        pass


def hello_obj():
    ox, oy, w, h = main_bounds()
    ax = bool(AXIsProcessTrusted()) if AXIsProcessTrusted else False
    sr = bool(CGPreflightScreenCaptureAccess()) if CGPreflightScreenCaptureAccess else False
    return {"hello": 1, "ax": ax, "sr": sr, "host": HOSTNAME,
            "w": int(w), "h": int(h)}


def handle_client(sock):
    conn = None
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        sock.settimeout(10)
        head, rest = read_http_request(sock)
        if head is None:
            return
        lines = head.decode("latin-1").split("\r\n")
        parts = lines[0].split(" ")
        if len(parts) < 2 or parts[0] != "GET":
            http_reply(sock, 403, "Forbidden", b"forbidden")
            return
        headers = {}
        for ln in lines[1:]:
            k, _, v = ln.partition(":")
            headers[k.strip().lower()] = v.strip()
        u = urllib.parse.urlsplit(parts[1])
        q = urllib.parse.parse_qs(u.query)
        pin = (q.get("k") or [""])[0]
        if not hmac.compare_digest(pin.encode("utf-8"), PIN.encode("utf-8")):
            http_reply(sock, 403, "Forbidden", b"forbidden")
            return
        if u.path == "/ws" and "websocket" in headers.get("upgrade", "").lower():
            key = headers.get("sec-websocket-key")
            if not key:
                http_reply(sock, 400, "Bad Request", b"bad request")
                return
            acc = base64.b64encode(hashlib.sha1(key.encode() + GUID).digest()).decode()
            sock.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                          "Connection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n"
                          % acc).encode())
            sock.settimeout(None)
            conn = Conn(sock)
            with CLIENTS_LOCK:
                CLIENTS.add(conn)
            conn.send_json(hello_obj())
            ws_loop(conn, bytearray(rest))
        elif u.path in ("/", "/index.html"):
            if INDEX is None:
                load_index()
            http_reply(sock, 200, "OK", INDEX or INDEX_PLACEHOLDER,
                       "text/html; charset=utf-8")
        else:
            http_reply(sock, 404, "Not Found", b"not found")
    except Exception:
        pass
    finally:
        if conn is not None:
            conn.release_inputs()
            conn.close()
            with CLIENTS_LOCK:
                CLIENTS.discard(conn)
        try:
            sock.close()
        except Exception:
            pass


def accept_loop(lsock):
    while True:
        try:
            s, _a = lsock.accept()
        except OSError:
            return
        threading.Thread(target=handle_client, args=(s,), daemon=True).start()


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------

def get_pin(new):
    path = os.path.expanduser("~/.mac-remote-pin")
    if not new:
        try:
            with open(path) as f:
                p = f.read().strip()
            if re.match(r"^[a-z0-9]{6}$", p):
                return p
        except OSError:
            pass
    alpha = string.ascii_lowercase + string.digits
    p = "".join(secrets.choice(alpha) for _ in range(6))
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(p + "\n")
    except OSError:
        pass
    return p


def local_ips():
    ips = []
    try:
        out = subprocess.run(["/sbin/ifconfig"], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, timeout=5).stdout.decode()
        for m in re.finditer(r"^\s+inet (\d+\.\d+\.\d+\.\d+)", out, re.M):
            ip = m.group(1)
            if not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.append(ip)
    except Exception:
        pass
    return ips


def local_hostname():
    try:
        out = subprocess.run(["/usr/sbin/scutil", "--get", "LocalHostName"],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=5).stdout.decode().strip()
        if out:
            return out
    except Exception:
        pass
    return socket.gethostname().split(".")[0]


def main():
    global PIN, HOSTNAME
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--new-pin", action="store_true")
    ap.add_argument("--prompt-ax", action="store_true",
                    help="ask macOS to show the Accessibility permission prompt if missing")
    args = ap.parse_args()

    # Run as a background agent: no Dock icon (otherwise the Python rocket
    # appears and bounces forever, since we never run an NSApplication loop).
    try:
        with Pool():
            app = m_id(cls("NSApplication"), sel("sharedApplication"))
            if app:
                _msg(c_bool, c_long)(app, sel("setActivationPolicy:"), 2)
    except Exception:
        pass

    def _term(_sig, _frm):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _term)

    if args.prompt_ax and not (AXIsProcessTrusted and AXIsProcessTrusted()):
        # Adds the launching app to the Accessibility list and shows the system prompt.
        try:
            f = _proto(appsvc, "AXIsProcessTrustedWithOptions", c_bool, [c_void_p])
            k = c_void_p.in_dll(appsvc, "kAXTrustedCheckOptionPrompt").value
            v = c_void_p.in_dll(cf, "kCFBooleanTrue").value
            kcb = (ctypes.c_byte * 1).in_dll(cf, "kCFTypeDictionaryKeyCallBacks")
            vcb = (ctypes.c_byte * 1).in_dll(cf, "kCFTypeDictionaryValueCallBacks")
            d = CFDictionaryCreate(None, (c_void_p * 1)(k), (c_void_p * 1)(v), 1,
                                   addressof(kcb), addressof(vcb))
            f(d)
            CFRelease(d)
        except Exception:
            pass

    PIN = get_pin(args.new_pin)
    HOSTNAME = local_hostname()
    load_index()
    resync()
    detect_capture()

    ls = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    ls.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    ls.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    ls.bind(("0.0.0.0", args.port))
    ls.listen(16)

    print("Mac Remote running. Open one of these on your phone (same Wi-Fi, or with the Mac on the phone hotspot):")
    print("  http://%s.local:%d/?k=%s" % (HOSTNAME, args.port, PIN))
    for ip in local_ips():
        print("  http://%s:%d/?k=%s" % (ip, args.port, PIN))
    if not (AXIsProcessTrusted and AXIsProcessTrusted()):
        print("WARNING: Accessibility permission is NOT granted - mouse/keyboard input "
              "will be ignored. Enable the app running this script (Terminal, iTerm, "
              "etc.) in System Settings > Privacy & Security > Accessibility, then "
              "restart this script.")
    if CAPTURE_METHOD is None:
        print("Note: screen capture unavailable (screen view disabled).")
    else:
        print("Screen capture: %s (~%d ms/frame)" % (CAPTURE_METHOD, CAPTURE_MS or 0))
    sys.stdout.flush()

    threading.Thread(target=accept_loop, args=(ls,), daemon=True).start()

    # Main thread pumps the run loop so NSWorkspace stays up to date.
    mode = c_void_p.in_dll(cf, "kCFRunLoopDefaultMode").value
    try:
        while True:
            t = time.time()
            try:
                CFRunLoopRunInMode(mode, 0.25, False)
            except Exception:
                pass
            if time.time() - t < 0.05:
                time.sleep(0.25)
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        try:
            ls.close()
        except Exception:
            pass
        with CLIENTS_LOCK:
            cs = list(CLIENTS)
        for c in cs:
            c.release_inputs()
            c.close()


if __name__ == "__main__":
    main()
