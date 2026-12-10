#!/data/data/com.termux/files/usr/bin/python
# Monitor renderu: slucha kanalu ntfy i pokazuje postep Blendera w powiadomieniu.
import json
import os
import subprocess
import time
import urllib.request

TOPIC = open(os.path.expanduser("~/.config/render_topic")).read().strip()
NID = "render"
STATE = {"active": False, "last": 0.0, "iv": 180, "avg": 0.0, "stale_warned": False, "name": ""}


def dur(sec):
    sec = int(max(0, sec))
    h, rest = divmod(sec, 3600)
    m, s = divmod(rest, 60)
    if h:
        return f"{h} h {m:02d} min"
    if m:
        return f"{m} min {s:02d} s"
    return f"{s} s"


def clock(epoch):
    return time.strftime("%H:%M", time.localtime(epoch))


def notify(title, content, ongoing=False, alert=False):
    # Postep aktualizuje jedno stale powiadomienie (bez dzwieku).
    # Alarm to zawsze NOWE powiadomienie o innym id - Android dzwoni tylko przy nowym.
    if alert:
        subprocess.run(["termux-notification-remove", NID])
        nid = f"{NID}_alarm_{time.time_ns()}"
        cmd = ["termux-notification", "--id", nid, "--title", title, "--content", content,
               "--priority", "high", "--sound", "--vibrate", "600,250,600,250,600"]
    else:
        cmd = ["termux-notification", "--id", NID, "--title", title, "--content", content,
               "--priority", "low"]
        if ongoing:
            cmd += ["--ongoing", "--alert-once"]
    subprocess.run(cmd)


def say(text):
    subprocess.Popen(["termux-tts-speak", text])


def handle(d, fresh):
    ev = d.get("ev")
    name = d.get("name", "?")
    STATE["last"] = time.time()
    STATE["stale_warned"] = False
    STATE["iv"] = d.get("iv", STATE["iv"])
    STATE["name"] = name

    if ev == "test":
        notify("Render Alarm: polaczenie OK", f"Test z Blendera ({name}) dotarl o {clock(d.get('t', time.time()))}",
               alert=fresh)
        return

    if ev == "start":
        STATE["active"] = True
        notify(f"Render: {name}", f"Wystartowal o {clock(d.get('t', time.time()))}", ongoing=True)
        return

    if ev == "progress":
        STATE["active"] = True
        STATE["avg"] = d.get("avg") or 0.0
        if d.get("anim"):
            done, total = d.get("done", 0), max(1, d.get("total", 1))
            pct = int(100 * done / total)
            line = f"Klatka {d.get('frame')} | {done}/{total} ({pct}%) | {dur(STATE['avg'])}/kl"
            if d.get("eta"):
                line += f" | koniec ~{clock(d['eta'])} (za {dur(d['eta'] - time.time())})"
        else:
            line = f"Renderuje od {dur(d.get('elapsed', 0))}"
        notify(f"Render: {name}", line + f" | akt. {clock(d.get('t', time.time()))}", ongoing=True)
        return

    if ev == "done":
        STATE["active"] = False
        extra = ""
        if d.get("anim"):
            extra = f", {d.get('done')} kl., sr. {dur(d.get('avg') or 0)}/kl"
        notify(f"Render skonczony: {name}", f"Czas {dur(d.get('elapsed', 0))}{extra} | {clock(d.get('t', time.time()))}",
               alert=fresh)
        if fresh:
            say("Render skończony")
        return

    if ev == "cancel":
        STATE["active"] = False
        notify(f"Render przerwany: {name}", f"Po {dur(d.get('elapsed', 0))} | {clock(d.get('t', time.time()))}",
               alert=fresh)
        if fresh:
            say("Render przerwany")


def check_stale():
    if not STATE["active"] or STATE["stale_warned"]:
        return
    limit = max(600, 2 * STATE["iv"] + 3 * STATE["avg"])
    silent = time.time() - STATE["last"]
    if silent > limit:
        STATE["stale_warned"] = True
        notify(f"Brak sygnalu z Blendera: {STATE['name']}",
               f"Cisza od {dur(silent)}. Blender mogl sie wysypac albo komputer stracil siec.", alert=True)
        say("Brak sygnału z Blendera")


def main():
    since = "1h"
    while True:
        try:
            url = f"https://ntfy.sh/{TOPIC}/json?since={since}"
            with urllib.request.urlopen(url, timeout=90) as resp:
                for raw in resp:
                    msg = json.loads(raw)
                    if msg.get("event") == "message":
                        since = msg.get("id", since)
                        try:
                            data = json.loads(msg.get("message", ""))
                        except ValueError:
                            continue
                        handle(data, fresh=time.time() - msg.get("time", 0) < 180)
                    check_stale()
        except Exception as exc:
            print(time.strftime("%H:%M:%S"), "polaczenie:", exc, flush=True)
            check_stale()
            time.sleep(15)


if __name__ == "__main__":
    main()
#!/data/data/com.termux/files/usr/bin/python
# Monitor renderu: slucha kanalu ntfy i pokazuje postep Blendera w powiadomieniu.
import json
import os
import subprocess
import time
import urllib.request

TOPIC = open(os.path.expanduser("~/.config/render_topic")).read().strip()
NID = "render"
STATE = {"active": False, "last": 0.0, "iv": 180, "avg": 0.0, "stale_warned": False, "name": ""}


def dur(sec):
    sec = int(max(0, sec))
    h, rest = divmod(sec, 3600)
    m, s = divmod(rest, 60)
    if h:
        return f"{h} h {m:02d} min"
    if m:
        return f"{m} min {s:02d} s"
    return f"{s} s"


def clock(epoch):
    return time.strftime("%H:%M", time.localtime(epoch))


def notify(title, content, ongoing=False, alert=False):
    cmd = ["termux-notification", "--id", NID, "--title", title, "--content", content,
           "--priority", "high" if alert else "low"]
    if ongoing:
        cmd += ["--ongoing", "--alert-once"]
    if alert:
        cmd += ["--sound", "--vibrate", "600,250,600,250,600"]
    subprocess.run(cmd)


def say(text):
    subprocess.Popen(["termux-tts-speak", text])


def handle(d, fresh):
    ev = d.get("ev")
    name = d.get("name", "?")
    STATE["last"] = time.time()
    STATE["stale_warned"] = False
    STATE["iv"] = d.get("iv", STATE["iv"])
    STATE["name"] = name

    if ev == "test":
        notify("Render Alarm: polaczenie OK", f"Test z Blendera ({name}) dotarl o {clock(d.get('t', time.time()))}",
               alert=fresh)
        return

    if ev == "start":
        STATE["active"] = True
        notify(f"Render: {name}", f"Wystartowal o {clock(d.get('t', time.time()))}", ongoing=True)
        return

    if ev == "progress":
        STATE["active"] = True
        STATE["avg"] = d.get("avg") or 0.0
        if d.get("anim"):
            done, total = d.get("done", 0), max(1, d.get("total", 1))
            pct = int(100 * done / total)
            line = f"Klatka {d.get('frame')} | {done}/{total} ({pct}%) | {dur(STATE['avg'])}/kl"
            if d.get("eta"):
                line += f" | koniec ~{clock(d['eta'])} (za {dur(d['eta'] - time.time())})"
        else:
            line = f"Renderuje od {dur(d.get('elapsed', 0))}"
        notify(f"Render: {name}", line + f" | akt. {clock(d.get('t', time.time()))}", ongoing=True)
        return

    if ev == "done":
        STATE["active"] = False
        extra = ""
        if d.get("anim"):
            extra = f", {d.get('done')} kl., sr. {dur(d.get('avg') or 0)}/kl"
        notify(f"Render skonczony: {name}", f"Czas {dur(d.get('elapsed', 0))}{extra} | {clock(d.get('t', time.time()))}",
               alert=fresh)
        if fresh:
            say("Render skończony")
        return

    if ev == "cancel":
        STATE["active"] = False
        notify(f"Render przerwany: {name}", f"Po {dur(d.get('elapsed', 0))} | {clock(d.get('t', time.time()))}",
               alert=fresh)
        if fresh:
            say("Render przerwany")


def check_stale():
    if not STATE["active"] or STATE["stale_warned"]:
        return
    limit = max(600, 2 * STATE["iv"] + 3 * STATE["avg"])
    silent = time.time() - STATE["last"]
    if silent > limit:
        STATE["stale_warned"] = True
        notify(f"Brak sygnalu z Blendera: {STATE['name']}",
               f"Cisza od {dur(silent)}. Blender mogl sie wysypac albo komputer stracil siec.", alert=True)
        say("Brak sygnału z Blendera")


def main():
    since = "1h"
    while True:
        try:
            url = f"https://ntfy.sh/{TOPIC}/json?since={since}"
            with urllib.request.urlopen(url, timeout=90) as resp:
                for raw in resp:
                    msg = json.loads(raw)
                    if msg.get("event") == "message":
                        since = msg.get("id", since)
                        try:
                            data = json.loads(msg.get("message", ""))
                        except ValueError:
                            continue
                        handle(data, fresh=time.time() - msg.get("time", 0) < 180)
                    check_stale()
        except Exception as exc:
            print(time.strftime("%H:%M:%S"), "polaczenie:", exc, flush=True)
            check_stale()
            time.sleep(15)


if __name__ == "__main__":
    main()
