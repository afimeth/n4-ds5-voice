#!/usr/bin/env python3
"""n4-ds5-tts: POST text -> 4-channel 48 kHz WAV for the DualSense haptic actuators (ch3/4), ready for tinyplay.
Runs on an always-on host; the TV box fetches the WAV and plays it. GET /health."""
import io, os, re, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import n4_ds5_voice as v
import numpy as np, wave

MAXC = int(os.environ.get("N4_DS5_MAXCHARS", "160"))

def clip_text(t):
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= MAXC: return t
    cut = t[:MAXC]; m = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[: m + 1] if m > 40 else cut.rsplit(" ", 1)[0]

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path.startswith("/health"):
            b = b"ok\n"; self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        else: self.send_error(404)
    def do_POST(self):
        if not self.path.startswith("/tts"): return self.send_error(404)
        n = int(self.headers.get("Content-Length", 0)); text = clip_text(self.rfile.read(n).decode("utf-8", "replace"))
        if not text: return self.send_error(400, "empty")
        t0 = time.time()
        y = v.shape(v.tts(text, "tr", 1.6), "bandeq", 0.6)
        s = (np.clip(y, -1, 1) * 32767).astype("<i2"); fr = np.zeros((len(s), 4), "<i2"); fr[:, 2] = s; fr[:, 3] = s
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w: w.setnchannels(4); w.setsampwidth(2); w.setframerate(v.SR); w.writeframes(fr.tobytes())
        b = buf.getvalue()
        self.send_response(200); self.send_header("Content-Type", "audio/wav"); self.send_header("Content-Length", str(len(b)))
        self.send_header("X-N4-Render-Ms", str(int((time.time() - t0) * 1000))); self.end_headers(); self.wfile.write(b)

if __name__ == "__main__":
    host, port = os.environ.get("N4_DS5_BIND", "127.0.0.1"), int(os.environ.get("N4_DS5_PORT", "8797"))
    ThreadingHTTPServer((host, port), H).serve_forever()
