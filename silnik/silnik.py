#!/data/data/com.termux/files/usr/bin/python
# -*- coding: utf-8 -*-
"""
Wirtualny silnik dla telefonu (Termux).
- przeciazenie (gaz/hamowanie) z akcelerometru telefonu  -> termux-sensor
- predkosc z GPS                                          -> termux-location
- dzwiek skladany na zywo (numpy) i grany przez pacat -> wyjscie Androida -> Bluetooth do auta

Tryby:
  --live            : odczyt z sensorow + granie na zywo (na telefonie)
  --demo PLIK.wav   : render symulowanego przejazdu do WAV (do testu brzmienia)
Profil: --profil {rajdowka,odrzutowiec,kosmos}  (albo plik ~/.config/silnik_profil)
"""
import sys, os, json, time, math, threading, subprocess, argparse, struct, wave

import numpy as np

# ---------------- parametry pojazdu (MINI, max 160 km/h) ----------------
V_MAX = 160.0
IDLE = 950.0
REDLINE = 7200.0
FS = 22050            # czestotliwosc probkowania audio
BLOCK = 1024          # probki na blok (~46 ms)
A_REF = 3.0           # m/s^2 - przyspieszenie traktowane jako "pelny gaz"

GEARS = [(0,32),(28,58),(52,88),(82,118),(112,145),(138,168)]

def gear_index(v):
    g = 0
    for i,(lo,hi) in enumerate(GEARS):
        if v >= lo: g = i
    return g

def rpm_for(v):
    if v < 1.5: return IDLE
    lo,hi = GEARS[gear_index(v)]
    t = (v-lo)/(hi-lo)
    t = max(0.0, min(1.15, t))
    return IDLE + (REDLINE-IDLE)*t

# ---------------- wspolny stan (ustawiany przez sensory, czytany przez audio) ----------------
class State:
    def __init__(self):
        self.speed = 0.0        # km/h (z GPS)
        self.accel_mag = 0.0    # m/s^2 (z akcelerometru, pozioma intensywnosc)
        self.speed_prev = 0.0
        self.t_speed = time.time()
        self.dvdt = 0.0         # trend predkosci (gaz vs hamowanie)
        self.run = True

ST = State()

# ---------------- syntezatory (numpy, ciagla faza miedzy blokami) ----------------
class Synth:
    def __init__(self, profile, fs=FS):
        self.p = profile
        self.fs = fs
        self.ph = 0.0           # faza podstawowa
        self.ph2 = 0.0          # faza pomocnicza (mod/sub)
        self.ph3 = 0.0
        self.hp_prev_in = 0.0   # stan prostego filtra
        self.hp_prev_out = 0.0

    def block(self, v, rpm, thr, n=BLOCK):
        fs = self.fs
        rn = (rpm-IDLE)/(REDLINE-IDLE)
        rn = max(0.0, min(1.2, rn))
        vn = max(0.0, min(1.0, v/V_MAX))
        t = np.arange(n)
        if self.p == 'rajdowka':
            fire = rpm/60.0*2.0                       # czest. zaplonow (4 cyl, 4-suw)
            w = 2*math.pi*fire/fs
            base = self.ph + w*t
            ks   = [1,2,3,4,6]
            amps = [0.5,0.32,0.22,0.14,0.08]
            bright = 0.35 + 0.65*thr + 0.3*rn
            sig = np.zeros(n)
            for k,a in zip(ks,amps):
                hg = a * (1.0 if k<=2 else bright)    # wyzsze harmoniczne rosna z gazem
                sig += hg*np.sin(k*base)
            self.ph = (self.ph + w*n) % (2*math.pi)
            sig = np.tanh(2.2*sig)
            noise = (np.random.rand(n)*2-1)
            sig *= (1.0 + 0.15*thr*noise)             # chropowatosc dolotu
            sig *= (0.5 + 0.4*rn)
        elif self.p == 'odrzutowiec':
            noise = (np.random.rand(n)*2-1)
            # prosty highpass (jasnosc rosnie z predkoscia), stan miedzy blokami
            a = 0.55 + 0.4*vn
            y = np.empty(n); pi_=self.hp_prev_in; po=self.hp_prev_out
            for i in range(n):
                xi = noise[i]
                po = a*(po + xi - pi_); pi_ = xi
                y[i] = po
            self.hp_prev_in = pi_; self.hp_prev_out = po
            whoosh = y*(0.25+0.55*vn+0.25*thr)
            ft = 300.0 + vn*2600.0                    # turbina
            w = 2*math.pi*ft/fs
            base = self.ph + w*t
            turb = (0.18+0.18*thr)*np.sin(base) + (0.08+0.08*thr)*np.sin(2*base)
            self.ph = (self.ph + w*n) % (2*math.pi)
            sig = whoosh + turb
        else:  # kosmos
            basef = 130.0 + vn*520.0
            modf  = basef*1.5
            idx   = 40.0 + thr*420.0 + vn*120.0
            wm = 2*math.pi*modf/fs
            mph = self.ph2 + wm*t
            self.ph2 = (self.ph2 + wm*n) % (2*math.pi)
            # FM: calkowanie chwilowej czestotliwosci nosnej modulowanej
            fm = basef + idx*np.sin(mph)
            dphi = 2*math.pi*fm/fs
            ph = self.ph + np.cumsum(dphi)
            self.ph = ph[-1] % (2*math.pi)
            carrier = (0.12+vn*0.22)*np.sin(ph)
            ws = 2*math.pi*(basef*0.5)/fs
            subp = self.ph3 + ws*t
            self.ph3 = (self.ph3 + ws*n) % (2*math.pi)
            sub = 0.18*np.sin(subp)
            vib = 1.0 + 0.02*np.sin(2*math.pi*6.0/fs*t)
            sig = (carrier+sub)*vib
            sig *= (0.6 + vn*0.5 + thr*0.3)
        # bezpieczny poziom
        sig = np.clip(sig, -1.0, 1.0)
        return sig

# ---------------- watki sensorow (tylko --live, na telefonie) ----------------
def gps_thread():
    while ST.run:
        try:
            out = subprocess.run(["termux-location","-p","gps","-r","once"],
                                 capture_output=True, text=True, timeout=25)
            d = json.loads(out.stdout or "{}")
            sp = d.get("speed", None)       # m/s
            if sp is not None:
                v = max(0.0, float(sp))*3.6
                now = time.time(); dt = max(0.2, now-ST.t_speed)
                ST.dvdt = (v-ST.speed_prev)/dt
                ST.speed_prev = v; ST.t_speed = now
                ST.speed = v
        except Exception as e:
            sys.stderr.write("gps: %s\n"%e); sys.stderr.flush()
        time.sleep(1.0)

def accel_thread():
    # strumien z akcelerometru liniowego (bez grawitacji); fallback do zwyklego
    for sensor in ("linear","accel"):
        try:
            proc = subprocess.Popen(["termux-sensor","-s",sensor,"-d","60"],
                                    stdout=subprocess.PIPE, text=True)
        except Exception:
            continue
        buf=""; depth=0
        grav = np.zeros(3)
        while ST.run:
            line = proc.stdout.readline()
            if not line: break
            buf += line
            depth += line.count("{") - line.count("}")
            if depth<=0 and buf.strip():
                try:
                    obj = json.loads(buf)
                    vals=None
                    for k,v in obj.items():
                        if isinstance(v,dict) and "values" in v:
                            vals=v["values"]; break
                    if vals and len(vals)>=3:
                        a=np.array(vals[:3],dtype=float)
                        if sensor=="accel":
                            grav = 0.98*grav + 0.02*a   # wolna srednia = grawitacja
                            a = a-grav
                        ST.accel_mag = float(np.sqrt(a[0]**2+a[1]**2+a[2]**2))
                except Exception:
                    pass
                buf=""; depth=0
        try: proc.terminate()
        except Exception: pass
        return

# ---------------- petla live ----------------
def run_live(profile, volume=0.8):
    syn = Synth(profile)
    # pulseaudio -> Android AudioTrack (SLES) -> wyjscie systemowe -> A2DP do auta
    try:
        subprocess.run(["pulseaudio","--start","--exit-idle-time=-1",
                        "--load=module-sles-sink"], capture_output=True)
    except Exception as e:
        sys.stderr.write("pulseaudio: %s\n"%e)
    pac = subprocess.Popen(["pacat","--rate=%d"%FS,"--format=s16le",
                            "--channels=1","--latency-msec=60","--stream-name=silnik"],
                           stdin=subprocess.PIPE)
    threading.Thread(target=gps_thread, daemon=True).start()
    threading.Thread(target=accel_thread, daemon=True).start()
    cur_v=0.0; cur_thr=0.0
    try:
        while ST.run:
            # wygladzone wartosci docelowe
            cur_v += (ST.speed-cur_v)*0.2
            thr_target = max(0.0, min(1.0, ST.accel_mag/A_REF))
            cur_thr += (thr_target-cur_thr)*0.35
            rpm = rpm_for(cur_v) + (ST.dvdt>0)*cur_thr*450 - (ST.dvdt<-0.3)*cur_thr*250
            rpm = max(IDLE, min(REDLINE+300, rpm))
            sig = syn.block(cur_v, rpm, cur_thr)
            pcm = (sig*volume*32767).astype(np.int16).tobytes()
            pac.stdin.write(pcm); pac.stdin.flush()
    except (BrokenPipeError, KeyboardInterrupt):
        pass
    finally:
        ST.run=False
        try: pac.stdin.close()
        except Exception: pass
        try: pac.terminate()
        except Exception: pass

# ---------------- render demo (offline, do WAV) ----------------
def run_demo(profile, path, volume=0.8):
    syn = Synth(profile)
    # scenariusz: postoj, start, rozped 0->160, trzymanie, hamowanie->0, postoj
    plan = [(0,0,0.0),(1.2,0,0.0),(1.6,0,0.95),(9,160,0.9),
            (12,160,0.3),(17,0,0.0),(19,0,0.0)]
    dur = plan[-1][0]
    nblocks = int(dur*FS/BLOCK)
    frames=[]
    for b in range(nblocks):
        tsec = b*BLOCK/FS
        i=0
        while i<len(plan)-1 and tsec>plan[i+1][0]: i+=1
        a,bb = plan[i],plan[i+1]
        f=(tsec-a[0])/(bb[0]-a[0]); f=max(0,min(1,f))
        v = a[1]+(bb[1]-a[1])*f
        thr = a[2]+(bb[2]-a[2])*f
        rising = (bb[1]-a[1])>=0
        rpm = rpm_for(v) + (rising)*thr*450 - (not rising)*thr*250
        rpm = max(IDLE,min(REDLINE+300,rpm))
        sig = syn.block(v,rpm,thr)
        frames.append((sig*volume*32767).astype(np.int16))
    pcm = np.concatenate(frames)
    with wave.open(path,"w") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(FS)
        w.writeframes(pcm.tobytes())
    print("zapisano", path, "%.1fs"%dur)

def read_profile(cli):
    if cli: return cli
    try:
        return open(os.path.expanduser("~/.config/silnik_profil")).read().strip() or "rajdowka"
    except Exception:
        return "rajdowka"

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--live",action="store_true")
    ap.add_argument("--demo")
    ap.add_argument("--profil",choices=["rajdowka","odrzutowiec","kosmos"])
    ap.add_argument("--vol",type=float,default=0.8)
    args=ap.parse_args()
    prof=read_profile(args.profil)
    if args.demo:
        run_demo(prof,args.demo,args.vol)
    elif args.live:
        run_live(prof,args.vol)
    else:
        print("uzyj --live albo --demo plik.wav ; profil:",prof)
