import subprocess, sys, json, difflib, wave, numpy as np, os
TXT = "Merhaba, ben asistan. Bu ses kolun titreşim motorlarından geliyor, hoparlör kapalı."
def whisper(path):
    r = subprocess.run(["curl","-s","-m","60",os.environ.get("N4_WHISPER_URL","http://127.0.0.1:8790/inference"),"-F",f"file=@{path}","-F","response_format=json","-F","language=tr"],capture_output=True,text=True)
    try: return json.loads(r.stdout)["text"].strip()
    except Exception: return "ERR "+r.stdout[:100]
def mono(path, out, ch=None):
    w=wave.open(path); n=w.getnchannels(); x=np.frombuffer(w.readframes(w.getnframes()),"<i2").reshape(-1,n)
    y=(x[:,ch] if ch is not None else x.mean(axis=1)).astype("<i2")
    o=wave.open(out,"wb"); o.setnchannels(1); o.setsampwidth(2); o.setframerate(w.getframerate()); o.writeframes(y.tobytes())
def score(t): 
    norm=lambda s:"".join(c for c in s.lower() if c.isalnum() or c==" ")
    return round(difflib.SequenceMatcher(None,norm(TXT),norm(t)).ratio(),2)
for spec in sys.argv[1:]:
    mode, *extra = spec.split(":"); extra = sum([["--"+e.split("=")[0], e.split("=")[1]] for e in extra], [])
    w=f"out_{spec}.wav"; subprocess.run(["python3","n4_ds5_voice.py","render",TXT,w,"--mode",mode]+extra,check=True,stdout=subprocess.DEVNULL)
    mono(w,f"dig_{spec}.wav",ch=2); td=whisper(f"dig_{spec}.wav")
    r=subprocess.run(["python3","n4_ds5_voice.py","say",TXT,"--mode",mode,"--capture",f"cap_{spec}.wav"],capture_output=True,text=True)
    mono(f"cap_{spec}.wav",f"capm_{spec}.wav"); tc=whisper(f"capm_{spec}.wav")
    print(f"[{spec}] {r.stdout.strip()}\n  digital {score(td)}: {td}\n  mic     {score(tc)}: {tc}", flush=True)
