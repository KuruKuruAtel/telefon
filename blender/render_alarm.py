bl_info = {
    "name": "Render Alarm - telefon",
    "author": "Claude dla KuruKuru Studio",
    "version": (1, 0, 0),
    "blender": (3, 6, 0),
    "location": "Preferences > Add-ons > Render Alarm - telefon",
    "description": "Wysyla postep renderu, ETA i alarm konca na telefon (przez ntfy.sh)",
    "category": "Render",
}

# Dodatek NIE zmienia zadnych ustawien renderu ani sceny.
# Tylko nasluchuje zdarzen renderu i wysyla krotkie komunikaty na telefon.

import json
import threading
import time
import urllib.request

import bpy
from bpy.app.handlers import persistent

ADDON = __name__
S = {}  # stan biezacego renderu


class RA_Prefs(bpy.types.AddonPreferences):
    bl_idname = ADDON

    enabled: bpy.props.BoolProperty(name="Wlaczony", default=True)
    topic: bpy.props.StringProperty(name="Kanal (topic)", default="")
    interval: bpy.props.IntProperty(
        name="Aktualizacja co (s)", default=180, min=30, max=3600,
        description="Jak czesto wysylac postep. Darmowy ntfy.sh ma limit ok. 250 wiadomosci na dobe",
    )
    hide_name: bpy.props.BoolProperty(name="Ukryj nazwe pliku", default=False)

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "enabled")
        col.prop(self, "topic")
        col.prop(self, "interval")
        col.prop(self, "hide_name")
        col.operator("render_alarm.test", icon="EXPORT")


def _prefs():
    addon = bpy.context.preferences.addons.get(ADDON)
    return addon.preferences if addon else None


def _post(topic, payload):
    def worker():
        try:
            req = urllib.request.Request(
                "https://ntfy.sh/" + topic,
                data=json.dumps(payload).encode("utf-8"),
                method="POST",
            )
            urllib.request.urlopen(req, timeout=15).read()
        except Exception as exc:  # brak sieci nie moze przeszkodzic w renderze
            print("[Render Alarm] nie wyslano:", exc)

    threading.Thread(target=worker, daemon=True).start()


def _total_frames():
    return len(range(S["fs"], S["fe"] + 1, S["step"]))


def _remaining_frames():
    cur = S["cur"] if S["cur"] is not None else S["fs"] - S["step"]
    return len(range(cur + S["step"], S["fe"] + 1, S["step"]))


def _send(ev, force=False):
    if not S or S.get("off"):
        return
    now = time.time()
    if not force and now - S["last_sent"] < S["interval"]:
        return
    S["last_sent"] = now
    times = S["frame_times"][-10:]
    avg = sum(times) / len(times) if times else None
    payload = {
        "ev": ev,
        "name": S["name"],
        "anim": S["anim"],
        "frame": S["cur"],
        "done": S["done"],
        "total": _total_frames() if S["anim"] else 1,
        "avg": avg,
        "elapsed": now - S["t0"],
        "iv": S["interval"],
        "t": now,
    }
    if S["anim"] and avg:
        payload["eta"] = now + _remaining_frames() * avg
    _post(S["topic"], payload)


@persistent
def on_init(scene, *args):
    S.clear()
    p = _prefs()
    if not p or not p.enabled or not p.topic.strip():
        S["off"] = True
        return
    name = bpy.path.basename(bpy.data.filepath) or "bez_nazwy.blend"
    S.update(
        off=False,
        topic=p.topic.strip(),
        interval=p.interval,
        name="(ukryty)" if p.hide_name else name,
        fs=scene.frame_start,
        fe=scene.frame_end,
        step=max(1, scene.frame_step),
        t0=time.time(),
        done=0,
        frame_times=[],
        cur=None,
        fstart=None,
        pre_count=0,
        anim=False,
        last_sent=0.0,
    )
    _send("start", force=True)


@persistent
def on_pre(scene, *args):
    if not S or S.get("off"):
        return
    S["pre_count"] += 1
    S["cur"] = scene.frame_current
    S["fstart"] = time.time()
    if S["pre_count"] == 2:
        # druga klatka w tym samym renderze = animacja; od razu wysylamy pierwsze ETA
        S["anim"] = True
        S["cur"] = scene.frame_current - S["step"]
        _send("progress", force=True)
        S["cur"] = scene.frame_current


@persistent
def on_post(scene, *args):
    if not S or S.get("off") or S["fstart"] is None:
        return
    S["frame_times"].append(time.time() - S["fstart"])
    S["done"] += 1
    _send("progress")


@persistent
def on_complete(scene, *args):
    _send("done", force=True)
    S.clear()


@persistent
def on_cancel(scene, *args):
    _send("cancel", force=True)
    S.clear()


class RA_OT_test(bpy.types.Operator):
    bl_idname = "render_alarm.test"
    bl_label = "Wyslij test na telefon"

    def execute(self, context):
        p = _prefs()
        if not p or not p.topic.strip():
            self.report({"ERROR"}, "Najpierw wpisz kanal (topic)")
            return {"CANCELLED"}
        _post(p.topic.strip(), {"ev": "test", "name": bpy.path.basename(bpy.data.filepath) or "test", "t": time.time()})
        self.report({"INFO"}, "Wyslano test na telefon")
        return {"FINISHED"}


HANDLERS = (
    (bpy.app.handlers.render_init, on_init),
    (bpy.app.handlers.render_pre, on_pre),
    (bpy.app.handlers.render_post, on_post),
    (bpy.app.handlers.render_complete, on_complete),
    (bpy.app.handlers.render_cancel, on_cancel),
)


def register():
    bpy.utils.register_class(RA_Prefs)
    bpy.utils.register_class(RA_OT_test)
    for lst, fn in HANDLERS:
        for h in [h for h in lst if getattr(h, "__name__", "") == fn.__name__ and getattr(h, "__module__", "") == fn.__module__]:
            lst.remove(h)
        lst.append(fn)


def unregister():
    for lst, fn in HANDLERS:
        for h in [h for h in lst if getattr(h, "__name__", "") == fn.__name__ and getattr(h, "__module__", "") == fn.__module__]:
            lst.remove(h)
    bpy.utils.unregister_class(RA_OT_test)
    bpy.utils.unregister_class(RA_Prefs)
