#!/data/data/com.termux/files/usr/bin/python
# Agent zdalny: co minute pobiera repo "telefon" z GitHuba,
# odswieza przyciski i jednorazowo wykonuje nowe skrypty z folderu zadania/.
# Wynik kazdego zadania wysyla na prywatny kanal ntfy (~/.config/agent_topic).
# Wylaczenie: przycisk "Zdalne OFF" w widzecie.
import glob
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request

HOME = os.path.expanduser("~")
REPO = os.path.join(HOME, "telefon")
CACHE = os.path.join(HOME, ".cache")
DONE = os.path.join(CACHE, "agent_done.txt")
TOPIC = open(os.path.join(HOME, ".config", "agent_topic")).read().strip()
INTERVAL = int(os.environ.get("AGENT_INTERVAL", "60"))
SELF = os.path.abspath(__file__)


def log(*args):
    print(time.strftime("%H:%M:%S"), *args, flush=True)


def sh(cmd, timeout=120):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout, cwd=HOME)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def publish(payload):
    try:
        req = urllib.request.Request("https://ntfy.sh/" + TOPIC,
                                     data=json.dumps(payload).encode("utf-8"), method="POST")
        urllib.request.urlopen(req, timeout=20).read()
    except Exception as exc:
        log("publish:", exc)


def head():
    return sh(f"git -C {REPO} rev-parse HEAD")[1].strip()


def load_done():
    if not os.path.exists(DONE):
        return None
    return set(open(DONE).read().split())


def save_done(done):
    with open(DONE, "w") as f:
        f.write("\n".join(sorted(done)))


def refresh_shortcuts():
    tasks = os.path.join(HOME, ".shortcuts", "tasks")
    os.makedirs(tasks, exist_ok=True)
    for name in os.listdir(tasks):
        os.remove(os.path.join(tasks, name))
    src = os.path.join(REPO, "skroty")
    for name in os.listdir(src):
        dst = os.path.join(tasks, name)
        shutil.copy(os.path.join(src, name), dst)
        os.chmod(dst, 0o755)


def restart_monitor():
    pid_file = os.path.join(CACHE, "render_monitor.pid")
    if not os.path.exists(pid_file):
        return
    pid = open(pid_file).read().strip()
    if sh(f"kill -0 {pid}")[0] != 0:
        return
    sh(f"kill {pid}")
    proc = subprocess.Popen(["python", os.path.join(REPO, "render", "monitor.py")],
                            stdout=open(os.path.join(CACHE, "render_monitor.log"), "a"),
                            stderr=subprocess.STDOUT, start_new_session=True)
    with open(pid_file, "w") as f:
        f.write(str(proc.pid))
    log("monitor renderu zrestartowany")


def run_tasks(done):
    for path in sorted(glob.glob(os.path.join(REPO, "zadania", "*.sh"))):
        name = os.path.basename(path)
        if name in done:
            continue
        done.add(name)          # zapisane PRZED uruchomieniem - zadanie nigdy nie wykona sie dwa razy
        save_done(done)
        log("zadanie:", name)
        start = time.time()
        try:
            code, out = sh(f"bash '{path}'", timeout=600)
        except subprocess.TimeoutExpired:
            code, out = -1, "PRZERWANO: zadanie trwalo dluzej niz 10 min"
        publish({"ev": "wynik", "task": name, "code": code, "sec": round(time.time() - start, 1),
                 "out": out[-3000:]})
        subprocess.run(["termux-notification", "--id", "agent", "--title", "Claude wykonal zadanie",
                        "--content", f"{name} (kod {code})", "--priority", "low"])


def main():
    os.makedirs(CACHE, exist_ok=True)
    done = load_done()
    if done is None:
        # pierwsze uruchomienie: stare zadania uznajemy za wykonane
        done = {os.path.basename(p) for p in glob.glob(os.path.join(REPO, "zadania", "*.sh"))}
        save_done(done)
    publish({"ev": "agent_start", "head": head(), "t": time.time()})
    log("agent wystartowal", head())
    while True:
        try:
            old = head()
            code, out = sh(f"git -C {REPO} pull --ff-only -q", timeout=90)
            if code != 0:
                log("git pull:", out.strip()[-300:])
            new = head()
            if new != old:
                changed = sh(f"git -C {REPO} diff --name-only {old} {new}")[1]
                log("nowa wersja repo:", " ".join(changed.split()))
                refresh_shortcuts()
                if "render/monitor.py" in changed:
                    restart_monitor()
                if "agent/agent.py" in changed:
                    log("aktualizacja agenta - restart")
                    os.execv(sys.executable, [sys.executable, SELF])
            run_tasks(done)
        except Exception as exc:
            log("blad:", exc)
        time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
