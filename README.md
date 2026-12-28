# n4-ds5-voice: proof of concept

Makes a DualSense controller talk through its two haptic actuators instead of its speaker.

Pipeline: Piper text to speech -> 48 kHz -> band-pass 85-680 Hz with tilt and inverse EQ -> syllabic compressor ->
4-channel WAV (channels 3 and 4 are the actuators) -> played with `tinyplay` on a rooted Android box over adb.

## Measured with the controller's own microphone (single runs)

| test | energy at 160 Hz |
|---|---|
| silence | 44 |
| left actuator | 5719 |
| after a report with flag0=0x03 | 22 (haptics off) |
| after a report with flag0=0x00 | 5500 left / 3276 right |
| speaker muted | 4640 (haptics still work) |

- The actuators are usable from about 80 to 700 Hz: -10 dB at 630 Hz, -19 dB at 800 Hz, nothing above 1 kHz.
- If a rumble report set `UseRumbleNotHaptics`, audio haptics stay silent until a report clears that bit.
- Speech recognition on the recording matched the text by about 0.18-0.36 at normal speed and 0.56 when slower with EQ.
  It is understandable with effort, not clear speech.

```
pip install numpy scipy piper-tts
python3 n4_ds5_voice.py render "Merhaba" out.wav     # only makes the file
N4_BOX=192.0.2.20:5555 python3 n4_ds5_voice.py say "Merhaba"
```

Set `N4_PIPER` and `N4_VOICE_TR` to your Piper binary and voice. `n4_ds5_tts_server.py` serves the same WAV over
HTTP without authentication; it listens on localhost by default.
