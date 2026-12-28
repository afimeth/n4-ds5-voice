#!/usr/bin/env python3
"""n4-ds5-voice: speak through the DualSense's two haptic actuators (no internal speaker).

Measured on a rooted Android TV box (DualSense mic as sensor):
  - USB audio channels 3/4 (RL/RR) drive the left/right actuators; 1/2 (FL/FR) are speaker/headphone.
  - Usable band ~80-700 Hz (-10 dB @630, -19 dB @800, dead >1 kHz; the haptic low-pass is not unlockable via HID).
  - HID output report flag0 bit 0x02 (UseRumbleNotHaptics) disables audio haptics -> send flag0=0 before speaking.
  - Speaker mute (power_save byte 10 bit 0x20) keeps haptics working.

Usage: n4_ds5_voice.py render "metin" out.wav [--mode bandeq|band|fc50eq|fc35] [--rate 1.35] [--level 0.6] [--voice tr|en]
       n4_ds5_voice.py say "metin" [--mode ...]       (render + push + play on the box, speaker muted)
"""
import argparse, os, subprocess, sys, tempfile, wave
import numpy as np
from scipy import signal

HERE = os.path.dirname(os.path.abspath(__file__))
PIPER = os.environ.get("N4_PIPER", os.path.expanduser("~/.local/bin/piper"))
VOICES = {"tr": os.environ.get("N4_VOICE_TR", os.path.expanduser("~/.local/share/piper/tr_TR-dfki-medium.onnx")),
          "en": os.path.expanduser("~/.local/share/piper/en_US-ryan-high.onnx")}
ADB = ["adb", "-s", os.environ.get("N4_BOX", "192.0.2.20:5555")]
SR = 48000
LO, HI = 85.0, 680.0


def read_wav(path):
    with wave.open(path) as w:
        sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
        x = np.frombuffer(w.readframes(n), dtype="<i2").astype(np.float64) / 32768.0
    return x.reshape(-1, ch).mean(axis=1), sr


def tts(text, voice, rate=1.6):
    out = tempfile.mktemp(suffix=".wav")
    subprocess.run([PIPER, "-m", VOICES[voice], "-f", out, "--length-scale", str(rate), "--sentence-silence", "0.4"], input=text.encode(), check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    x, sr = read_wav(out); os.unlink(out)
    return signal.resample_poly(x, SR, sr)


def freq_compress(x, ratio, keep=200.0):
    """STFT bin remap: output bin f takes input energy from f/ratio above `keep` Hz (formants move into the band)."""
    n = 1024; hop = 256
    f, t, Z = signal.stft(x, SR, nperseg=n, noverlap=n - hop)
    out = np.zeros_like(Z)
    for i, fo in enumerate(f):
        fi = fo if fo <= keep else keep + (fo - keep) / ratio
        j = fi / (SR / n)
        if j >= len(f) - 1:
            continue
        j0 = int(j); a = j - j0
        mag = (1 - a) * np.abs(Z[j0]) + a * np.abs(Z[j0 + 1])
        out[i] = mag * np.exp(1j * np.angle(Z[i]))   # keep the output bin's phase: no smearing of the low band
    _, y = signal.istft(out, SR, nperseg=n, noverlap=n - hop)
    return y[: len(x)]


def shape(x, mode, level=0.92):
    if mode.startswith("fc"):
        x = freq_compress(x, int(mode[2:4]) / 100.0)
    sos = signal.butter(6, [LO, HI], "bandpass", fs=SR, output="sos")
    x = signal.sosfiltfilt(sos, x)
    # gentle tilt: +6 dB toward the top of the band, where the actuators roll off and consonant cues live
    sos_t = signal.butter(2, 350, "highpass", fs=SR, output="sos")
    x = x + 1.0 * signal.sosfiltfilt(sos_t, x)
    if "eq" in mode:   # inverse of the measured actuator roll-off (630 Hz -10 dB, 800 Hz -19 dB): extra +8 dB around 560-680 Hz
        sos_e = signal.butter(2, [520, 690], "bandpass", fs=SR, output="sos")
        x = x + 1.5 * signal.sosfiltfilt(sos_e, x)
    # syllabic compressor: 15 ms RMS envelope, ratio ~3:1, then peak normalize
    env = np.sqrt(signal.sosfiltfilt(signal.butter(2, 30, fs=SR, output="sos"), x * x).clip(1e-9))
    g = (env / env.max()) ** (-2.0 / 3.0)
    g = np.minimum(g, 12.0)
    y = x * g
    return level * y / (np.abs(y).max() + 1e-9)


def write4(path, mono):
    s = (np.clip(mono, -1, 1) * 32767).astype("<i2")
    frames = np.zeros((len(s), 4), dtype="<i2"); frames[:, 2] = s; frames[:, 3] = s
    with wave.open(path, "wb") as w:
        w.setnchannels(4); w.setsampwidth(2); w.setframerate(SR); w.writeframes(frames.tobytes())


def say_on_box(path, capture=None):
    secs = int(wave.open(path).getnframes() / SR) + 2
    subprocess.run(ADB + ["push", path, "/data/local/tmp/ds5/say.wav"], check=True, stdout=subprocess.DEVNULL)
    cap = f'tinycap /data/local/tmp/ds5/cap.wav -D $C -d 0 -c 2 -r 48000 -b 16 -T {secs} >/dev/null 2>&1 & cp=$!; sleep 0.3; ' if capture else ""
    waitcap = "wait $cp; " if capture else ""
    sh = ('cd /data/local/tmp/ds5; C=$(grep -m1 DualSense /proc/asound/cards | sed -n "s/^ *\\([0-9]*\\) .*/\\1/p"); '
          'H=$(for h in /sys/class/hidraw/hidraw*; do grep -q "HID_NAME=.*DualSense" $h/device/uevent && echo /dev/${h##*/}; done | head -1); '
          'printf "\\002\\000\\002\\000\\000\\000\\000\\000\\000\\000\\040" | dd of=$H bs=48 conv=sync 2>/dev/null; '   # flag0=0 (haptics), speaker mute
          + cap + 'tinyplay say.wav -D $C -d 0 >/dev/null 2>&1; echo play=$?; ' + waitcap +
          'printf "\\002\\000\\002" | dd of=$H bs=48 conv=sync 2>/dev/null')                                          # unmute, haptics mode stays
    script = tempfile.mktemp(suffix=".sh")
    with open(script, "w") as f:
        f.write(sh + "\n")
    subprocess.run(ADB + ["push", script, "/data/local/tmp/ds5/say.sh"], check=True, stdout=subprocess.DEVNULL)
    os.unlink(script)
    r = subprocess.run(ADB + ["shell", "su -c 'sh /data/local/tmp/ds5/say.sh'"], capture_output=True, text=True)
    if capture:
        subprocess.run(ADB + ["pull", "/data/local/tmp/ds5/cap.wav", capture], check=True, stdout=subprocess.DEVNULL)
    return r.stdout.strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["render", "say"]); ap.add_argument("text"); ap.add_argument("out", nargs="?")
    ap.add_argument("--mode", default="bandeq"); ap.add_argument("--voice", default="tr"); ap.add_argument("--capture")
    ap.add_argument("--rate", type=float, default=1.6); ap.add_argument("--level", type=float, default=0.6)
    a = ap.parse_args()
    y = shape(tts(a.text, a.voice, a.rate), a.mode, a.level)
    out = a.out or tempfile.mktemp(suffix=".wav"); write4(out, y)
    if a.cmd == "say":
        print(say_on_box(out, a.capture))
    else:
        print(out)


if __name__ == "__main__":
    main()
