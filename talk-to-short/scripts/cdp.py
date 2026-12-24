#!/usr/bin/env python3
"""Drive an installed Chromium-family browser headless. Standard library only.

Used by gather.py (capture a site), cards.py (draw text and graphics as PNG) and
frame.py (find the face). No Node, no Playwright, no download: it talks the
DevTools protocol over a WebSocket to the browser already on the machine.

    from cdp import Browser
    with Browser(width=540, height=960, scale=2) as b:
        b.goto("https://example.com")
        b.screenshot("page.png")
"""
import base64
import json
import os
import platform
import shutil
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

__all__ = ["Browser", "find_browser", "BrowserNotFound"]


class BrowserNotFound(RuntimeError):
    pass


def find_browser():
    """Path of Chrome, Edge, Brave or Chromium. TALK_TO_SHORT_BROWSER overrides."""
    env = os.environ.get("TALK_TO_SHORT_BROWSER")
    if env and Path(env).exists():
        return env
    system = platform.system()
    candidates = []
    if system == "Darwin":
        apps = ["Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium", "Google Chrome Canary"]
        for root in ("/Applications", str(Path.home() / "Applications")):
            for app in apps:
                candidates.append(f"{root}/{app}.app/Contents/MacOS/{app}")
    elif system == "Windows":
        roots = [os.environ.get(k, "") for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        for root in filter(None, roots):
            candidates += [
                rf"{root}\Google\Chrome\Application\chrome.exe",
                rf"{root}\Microsoft\Edge\Application\msedge.exe",
                rf"{root}\BraveSoftware\Brave-Browser\Application\brave.exe",
                rf"{root}\Chromium\Application\chrome.exe",
            ]
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                 "microsoft-edge", "brave-browser", "chrome"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    for c in candidates:
        if Path(c).exists():
            return c
    raise BrowserNotFound(
        "No Chrome, Edge, Brave or Chromium found. Install one (all are free), "
        "or set TALK_TO_SHORT_BROWSER to its executable.")


class _WebSocket:
    """Just enough RFC 6455 for the DevTools protocol (text frames, client side)."""

    def __init__(self, url, timeout=60):
        assert url.startswith("ws://"), url
        hostport, _, path = url[5:].partition("/")
        host, _, port = hostport.partition(":")
        self.sock = socket.create_connection((host, int(port or 80)), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((
            f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\n"
            f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("browser closed the connection during handshake")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError("WebSocket handshake refused: " + head[:120].decode("latin1"))
        self.buf = head.split(b"\r\n\r\n", 1)[1]
        self.parts = []

    def settimeout(self, t):
        self.sock.settimeout(t)

    def _fill(self, n):
        """Make sure n bytes are buffered, without consuming them (a timeout here loses nothing)."""
        while len(self.buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self.buf)))
            if not chunk:
                raise ConnectionError("browser closed the connection")
            self.buf += chunk

    def send(self, text):
        data = text.encode()
        n = len(data)
        head = bytearray([0x81])
        if n < 126:
            head.append(0x80 | n)
        elif n < 65536:
            head.append(0x80 | 126)
            head += struct.pack(">H", n)
        else:
            head.append(0x80 | 127)
            head += struct.pack(">Q", n)
        mask = os.urandom(4)
        head += mask
        # XOR with the mask, fast enough for megabyte payloads
        full = (mask * (n // 4 + 1))[:n]
        masked = (int.from_bytes(data, "big") ^ int.from_bytes(full, "big")).to_bytes(n, "big") if n else b""
        self.sock.sendall(bytes(head) + masked)

    def recv(self):
        while True:
            # read one whole frame from the buffer before consuming any of it
            self._fill(2)
            b1, b2 = self.buf[0], self.buf[1]
            fin, opcode = b1 & 0x80, b1 & 0x0F
            n, pos = b2 & 0x7F, 2
            if n == 126:
                self._fill(4)
                n, pos = struct.unpack(">H", self.buf[2:4])[0], 4
            elif n == 127:
                self._fill(10)
                n, pos = struct.unpack(">Q", self.buf[2:10])[0], 10
            mask = None
            if b2 & 0x80:
                self._fill(pos + 4)
                mask, pos = self.buf[pos:pos + 4], pos + 4
            self._fill(pos + n)
            payload, self.buf = self.buf[pos:pos + n], self.buf[pos + n:]
            if mask:
                payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
            if opcode == 0x8:
                raise ConnectionError("browser closed the WebSocket")
            if opcode == 0x9:  # ping -> pong
                self.sock.sendall(bytes([0x8A, 0x80]) + os.urandom(4))
                continue
            if opcode == 0xA:
                continue
            self.parts.append(payload)
            if fin:
                out, self.parts = b"".join(self.parts).decode("utf-8", "replace"), []
                return out

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


class Browser:
    """One headless browser with one page."""

    def __init__(self, width=540, height=960, scale=2, mobile=False, extra_args=()):
        self.exe = find_browser()
        self.tmp = tempfile.mkdtemp(prefix="talk-to-short-browser-")
        self.width, self.height, self.scale = width, height, scale
        args = [
            self.exe, "--headless=new", "--remote-debugging-port=0",
            f"--user-data-dir={self.tmp}", "--no-first-run", "--no-default-browser-check",
            "--hide-scrollbars", "--mute-audio", "--disable-extensions",
            "--disable-background-networking", "--disable-sync", "--disable-translate",
            "--disable-features=Translate,MediaRouter,OptimizationHints",
            "--autoplay-policy=no-user-gesture-required",
            "--allow-file-access-from-files",
            f"--window-size={width},{height}", *extra_args, "about:blank",
        ]
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        port_file = Path(self.tmp) / "DevToolsActivePort"
        deadline = time.time() + 30
        while not port_file.exists() or not port_file.read_text().strip():
            if self.proc.poll() is not None:
                raise RuntimeError(f"browser exited at start (code {self.proc.returncode}): {self.exe}")
            if time.time() > deadline:
                self.close()
                raise RuntimeError("browser did not open its DevTools port in 30 s")
            time.sleep(0.1)
        self.port = int(port_file.read_text().split()[0])
        target = None
        deadline = time.time() + 15
        while target is None:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/list", timeout=5) as r:
                for t in json.load(r):
                    if t.get("type") == "page":
                        target = t
                        break
            if target is None:
                if time.time() > deadline:
                    self.close()
                    raise RuntimeError("browser has no page to drive")
                time.sleep(0.2)
        self.ws = _WebSocket(target["webSocketDebuggerUrl"])
        self._id = 0
        self.events = []
        self.call("Page.enable")
        self.call("Runtime.enable")
        self.set_viewport(width, height, scale, mobile)

    # -- protocol ---------------------------------------------------------
    def call(self, method, params=None, timeout=60):
        self._id += 1
        mid = self._id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        self.ws.settimeout(timeout)
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error'].get('message')}")
                return msg.get("result", {})
            if "method" in msg:
                self.events.append(msg)
                if len(self.events) > 2000:
                    del self.events[:1000]

    def wait_event(self, name, timeout=30):
        """True if the event arrives in time (also looks at ones already queued)."""
        for i, e in enumerate(self.events):
            if e.get("method") == name:
                del self.events[: i + 1]
                return True
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.ws.settimeout(max(0.1, deadline - time.time()))
            try:
                msg = json.loads(self.ws.recv())
            except (socket.timeout, TimeoutError):
                return False
            if msg.get("method") == name:
                return True
            if "method" in msg:
                self.events.append(msg)
        return False

    # -- page -------------------------------------------------------------
    def set_viewport(self, width, height, scale=None, mobile=False):
        self.width, self.height = width, height
        if scale:
            self.scale = scale
        self.call("Emulation.setDeviceMetricsOverride", {
            "width": width, "height": height, "deviceScaleFactor": self.scale, "mobile": mobile})

    def transparent(self, on=True):
        if on:
            self.call("Emulation.setDefaultBackgroundColorOverride",
                      {"color": {"r": 0, "g": 0, "b": 0, "a": 0}})
        else:
            self.call("Emulation.setDefaultBackgroundColorOverride", {})

    def goto(self, url, timeout=45, settle=1.0):
        """Load a page. Returns False when the load event never came (the page may still be usable)."""
        self.events.clear()
        res = self.call("Page.navigate", {"url": url}, timeout=timeout)
        if res.get("errorText"):
            raise RuntimeError(f"could not open {url}: {res['errorText']}")
        ok = self.wait_event("Page.loadEventFired", timeout=timeout)
        time.sleep(settle)
        return ok

    def goto_file(self, path, **kw):
        return self.goto(Path(path).resolve().as_uri(), **kw)

    def eval(self, js, timeout=60):
        """Run JavaScript (an expression; promises are awaited). Returns its JSON value."""
        res = self.call("Runtime.evaluate", {
            "expression": js, "returnByValue": True, "awaitPromise": True,
            "userGesture": True}, timeout=timeout)
        if "exceptionDetails" in res:
            d = res["exceptionDetails"]
            text = (d.get("exception") or {}).get("description") or d.get("text")
            raise RuntimeError(f"page script failed: {text}")
        return res.get("result", {}).get("value")

    def screenshot(self, path, clip=None, fmt="png", quality=None):
        """Save the viewport, or `clip` = (x, y, width, height) in CSS pixels of the page."""
        params = {"format": fmt, "captureBeyondViewport": True}
        if quality and fmt != "png":
            params["quality"] = quality
        if clip:
            x, y, w, h = clip
            params["clip"] = {"x": x, "y": y, "width": w, "height": h, "scale": 1}
        res = self.call("Page.captureScreenshot", params, timeout=120)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_bytes(base64.b64decode(res["data"]))
        return str(path)

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass
        try:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        except Exception:
            pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 3:
        print("usage: cdp.py <url-or-file> <out.png> [width height scale]")
        print("browser:", find_browser())
        sys.exit(0)
    w, h, s = (int(sys.argv[3]), int(sys.argv[4]), float(sys.argv[5])) if len(sys.argv) > 5 else (540, 960, 2)
    with Browser(w, h, s) as b:
        src = sys.argv[1]
        b.goto(src) if "://" in src else b.goto_file(src)
        print(b.screenshot(sys.argv[2]))
