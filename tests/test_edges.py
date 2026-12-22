"""Edge cases inside the app: hidden starts, odd data, offline, crashes, gapless audio. No network or account.
Run: dbus-run-session -- python3 tests/test_edges.py"""
import http.server
import json
import os
import sys
import tempfile
import threading
import time

HOME = tempfile.mkdtemp(prefix="cadence-edges-")
os.environ.update(CADENCE_HOME=HOME, CADENCE_MPRIS_ID="cadence_edges", CADENCE_BUS_SUFFIX="Edges",
                  QT_QPA_PLATFORM="offscreen", XDG_CONFIG_HOME=HOME + "/xdg",
                  QTWEBENGINE_CHROMIUM_FLAGS="--mute-audio --proxy-server=127.0.0.1:9")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.makedirs(HOME + "/config")
with open(HOME + "/config/settings.json", "w") as f:
    json.dump({"start_hidden": True, "zoom": 900, "volume_step": -4, "volume": 0.064, "lyrics_enabled": True}, f)

from PyQt6 import QtWebEngineWidgets  # noqa: F401,E402
from PyQt6.QtCore import QPoint, QPointF, QSize, Qt, QUrl  # noqa: E402
from PyQt6.QtGui import QResizeEvent, QWheelEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402
from PyQt6.QtWebEngineCore import QWebEngineScript  # noqa: E402

qapp = QApplication(["cadence-edges"])
qapp.setQuitOnLastWindowClosed(False)
from cadence import app as appmod, lyrics as lyr, paths, web as webmod  # noqa: E402
from cadence.ui import settingsdialog as sd  # noqa: E402
from cadence.ui.widgets import ElidedLabel, SeekBar  # noqa: E402

failures = []


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (" %s" % (extra,) if (extra and not cond) else ""), flush=True)
    if not cond:
        failures.append(name)


def spin(ms):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)


def until(fn, ms=8000):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        if fn():
            return True
        spin(30)
    return bool(fn())


errors = []
sys.excepthook = lambda *a: errors.append(a)
tray = {"up": True}
appmod.CadenceApp._tray_host = staticmethod(lambda: tray["up"])
appmod.setup_logging = lambda debug: None

# --- the reported bug
a = appmod.CadenceApp(qapp, hidden=False)
check("opening Cadence shows the window even with 'start in tray' on", a.window.isVisible())
check("settings out of range are clamped", a.settings["zoom"] == 3.0 and a.settings["volume_step"] == 1)
check("a volume saved by 1.0.0 sounds the same", abs(a.settings["volume_level"] - 0.4) < 0.001, a.settings["volume_level"])

# --- offline
check("offline shows the error page and schedules a retry",
      until(lambda: a._failed_url is not None and a._retry_timer.isActive()), a._failed_url)
spin(700)
n = a._retries
a._retry_timer.start(1)
check("the retry happens and backs off", until(lambda: a._retries > n), a._retries)

# --- tray
tray["up"] = False
quits = []
real_quit, a.quit = a.quit, lambda: quits.append(1)
a.window.close()
check("closing without a tray quits instead of vanishing", quits == [1])
tray["up"] = True
a.quit = real_quit
a.tray.setVisible(True)
a.can_hide = lambda: True
a.window.close()
check("closing with a tray hides", not a.window.isVisible())
del a.can_hide
tray["up"] = False
a._show_if_stranded()
check("hidden start without a tray brings the window up", a.window.isVisible())
tray["up"] = True

# --- window state
a.window.showMaximized()
spin(100)
a.window.toggle_fullscreen()
spin(100)
check("Escape is only taken in full screen", a.window._esc.isEnabled())
a.window.toggle_fullscreen()
spin(100)
check("leaving full screen returns to maximised", a.window.isMaximized() and not a.window._esc.isEnabled())
a.window.showMinimized()
spin(100)
a.show_window()
spin(100)
check("showing a minimised window keeps it maximised", a.window.isMaximized() and not a.window.isMinimized())

# --- player model
p = a.player
tracks = []
p.trackChanged.connect(lambda: tracks.append((p.video_id, p.is_ad)))
a.art.request = lambda url: None
a.lyrics.fetch = lambda *args: fetched.append(args)
fetched = []
a.window.lyrics.setVisible(True)
st = dict(videoId="one", title="A <b>x</b>\n & \ud83d", artist="Band\0", duration=0, playing=True, volume=0.4)
p.apply_state(st)
spin(600)
check("half emoji, NUL and newlines are cleaned", p.title == "A <b>x</b> & ?" and p.artist == "Band", repr(p.title))
check("lyrics wait for the track length", fetched == [] and a._lyrics_due)
p.apply_state(dict(st, duration=200))
spin(100)
check("lyrics are fetched once the length is known", len(fetched) == 1 and fetched[0][4] == 200, fetched)
p.apply_state(dict(st, duration=200, isAd=True))
spin(600)
p.apply_state(dict(st, duration=200))
spin(600)
check("an ad in the middle doesn't count as a new song", tracks == [("one", False)], tracks)
p.apply_state(dict(st, videoId="two", duration=200, isAd=True))
spin(600)
p.apply_state(dict(st, videoId="two", duration=200))
spin(600)
check("a song after an ad is announced", tracks[-2:] == [("two", True), ("two", False)], tracks)

p.set_volume(0.0)
p.toggle_mute()
check("mute button at zero volume brings the sound back", abs(p.volume - 0.4) < 0.01, p.volume)
a.settings.flush()
check("volume is saved", abs(json.loads(paths.SETTINGS_FILE.read_text())["volume_level"] - 0.4) < 0.01)
check("nan volume ignored", a.handle_command("volume", "nan").startswith("error") and p.volume > 0.3)
check("relative volume", a.handle_command("volume", "-10") == "ok" and abs(p.volume - 0.3) < 0.01, p.volume)

bar = a.window.bar
bar.seek._drag = True
p.apply_state(dict(st, videoId="three", duration=100))
check("a drag doesn't carry over to the next song", not bar.seek.dragging)
bar.seek._drag = True
p.apply_state(dict(st, videoId="three", duration=100, isAd=True))
check("a drag ends when seeking is disabled", not bar.seek.dragging)

(paths.CONFIG / "lyrics_offsets.json").write_text('{"three": "junk"}')
a._apply_lyric_offset()
check("junk lyric offsets are ignored", a.window.lyrics._user == 0.0)

a._art_url = "https://x.invalid/a.jpg"
a._art_img = object()
a._art_failed("https://x.invalid/a.jpg")
check("failed cover doesn't leave the previous one up", a._art_img is None)

p.reset()
spin(600)
check("nothing keeps 'playing' after the page goes away", not p.playing and not p.available)
check("lyrics panel is cleared too", a.window.lyrics._state == "message" and not a.window.lyrics._lines)

# --- sleep timer
cmds = []
p.command.connect(lambda n, x: cmds.append(n))
p.apply_state(dict(st, videoId="four", duration=100))
spin(600)
a.sleep.start_end_of_track()
p.last_cmd = ("volume", time.monotonic())
p.apply_state(dict(st, videoId="five", duration=100))
spin(600)
check("'end of track' still stops if the end was missed", "pause" in cmds and not a.sleep.active, cmds)
a.sleep.start_end_of_track()
p.next()
p.apply_state(dict(st, videoId="six", duration=100))
spin(600)
check("skipping moves 'end of track' to the new song", a.sleep.active)
a.sleep.cancel()

# --- render crashes
reloads = []
a.reload = lambda: reloads.append(1)
for _ in range(6):
    a._render_died("crashed", 1)
spin(2500)
check("a crash loop stops reloading", len(reloads) == 3 and a.window.banner.isVisible(), reloads)
a.window.show_banner("")

# --- links
norm = lambda u: (lambda q: q.toString() if q else None)(appmod.normalise_url(u))  # noqa: E731
W = "https://music.youtube.com/watch?v="
check("links are understood", [norm(u) for u in (
    "https://youtu.be/abc?si=1", "youtube.com/watch?v=abc", "https://www.youtube.com/shorts/abc", "https://youtu.be/",
    "https://evil.example/watch?v=abc", "file:///etc/passwd", "")] == [W + "abc", W + "abc", W + "abc", None, None, None, None])

# --- widgets
lab = ElidedLabel("")
lab.resize(600, 20)
lab.setText("<i>Song</i> & more")
check("a title that fits needs no hint", lab.toolTip() == "")
lab.resize(60, 20)
QApplication.sendEvent(lab, QResizeEvent(QSize(60, 20), QSize(600, 20)))
check("titles are never treated as markup", lab.textFormat() == Qt.TextFormat.PlainText and "&lt;i&gt;" in lab.toolTip())
sb = SeekBar()
sb.enable_wheel()
steps = []
sb.wheeled.connect(steps.append)


def wheel(d):
    sb.wheelEvent(QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, d), Qt.MouseButton.NoButton,
                              Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))


for _ in range(8):
    wheel(15)
wheel(-120)
check("touchpad scrolling is as gentle as a wheel", steps == [1, -1], steps)

# --- settings dialog and autostart
a.open_settings()
first = a._settings_dialog
first.close()
a.open_settings()
check("settings reopen with fresh values", a._settings_dialog is not first and a._settings_dialog.isVisible())
a.settings["autostart"] = True
a._settings_dialog._write_autostart()
check("login start goes to the tray", sd.autostart_enabled() and "--hidden" in sd._autostart_file().read_text())
a.settings["start_hidden"] = False
a._settings_dialog._write_autostart()
check("…or opens the window if you prefer", "--hidden" not in sd._autostart_file().read_text())
sd._autostart_file().write_text("[Desktop Entry]\nHidden=true\n")
check("an entry disabled by the desktop counts as off", not sd.autostart_enabled())
a._settings_dialog.close()

# --- lyrics service trouble
got = []
prov = lyr.LyricsProvider()
prov.loaded.connect(lambda vid, r: got.append(r))
prov._trouble = True
prov._run("v503", 0, [], 100)
check("a busy lyrics server isn't remembered as 'no lyrics'", got == [None] and prov._read_cache("v503") is None)
prov._write_cache("vmiss", lyr.LyricsResult())
check("a miss is remembered", prov._read_cache("vmiss") is not None)
old = time.time() - lyr.MISS_TTL - 60
os.utime(prov._cache_file("vmiss"), (old, old))
check("…but only for a week", prov._read_cache("vmiss") is None)
check("odd lyrics data is survived", lyr.LyricsProvider._best(
    [{"duration": "x", "syncedLyrics": 5}, None, {"duration": 100, "plainLyrics": "a\nb\nc\nd"}], 100) is not None)

# --- gapless clock, touch and volume, on a fake page
FAKE = """<!doctype html><div id=movie_player><video id=v></video></div><input id="volume-slider"><script>
const v=document.getElementById('v'), mp=document.getElementById('movie_player');
window.S={id:'t1',len:258,t:10,dur:258,paused:true}; window.seeks=[]; let vol=100;
for (const [k,g] of [['paused',()=>S.paused],['duration',()=>S.dur],['currentTime',()=>S.t]]) Object.defineProperty(v,k,{get:g});
mp.getVideoData=()=>({video_id:S.id,title:S.id,author:'B'}); mp.getDuration=()=>S.dur; mp.getCurrentTime=()=>S.t;
mp.getPlayerResponse=()=>({videoDetails:{videoId:S.id,lengthSeconds:String(S.len)}});
mp.getVolume=()=>vol; window.NORM=1;
mp.setVolume=x=>{vol=Math.floor(x); v.volume=vol/100*NORM}; mp.isMuted=()=>false; mp.seekTo=x=>seeks.push(x);
mp.playVideo=()=>{S.paused=false}; mp.pauseVideo=()=>{S.paused=true};
</script>"""
page = a.page
sc = QWebEngineScript()
sc.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
sc.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
sc.setSourceCode("window.__CADENCE_TEST=true;window.__CADENCE_VOLUME=null;")
for s in page.scripts().toList():
    page.scripts().remove(s)
page.scripts().insert(sc)
a._retry_timer.stop()
a._failed_url = None
a.bridge._install_script()


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(FAKE.encode())

    def log_message(self, *args):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
webmod.is_internal = lambda url: True
page.load(QUrl("http://127.0.0.1:%d/" % srv.server_port))

def js(code):
    out = []
    page.runJavaScript(code, out.append)
    until(lambda: out, 3000)
    return out[0] if out else None


def near(x, want):
    return isinstance(x, (int, float)) and abs(x - want) < 1e-6


check("fake page connects", until(lambda: p.video_id == "t1"), p.video_id)
js("v.dispatchEvent(new Event('loadstart'))")
check("saved volume is applied to a new page", until(lambda: near(js("v.volume"), 0.3 ** 3)), js("v.volume"))
for lvl in (0.02, 0.1, 0.314, 0.32, 0.9, 1.0):
    p.set_volume(lvl)
    spin(150)
    check("slider at %g%% gives exactly that loudness" % (lvl * 100), near(js("v.volume"), lvl ** 3), js("v.volume"))
spin(600)
p.set_volume(0.3)
spin(600)
check("the slider stays where you put it", p.volume == 0.3, p.volume)
js("window.NORM=0.5; mp.setVolume(mp.getVolume())")
check("the page's per-song levelling is respected", until(lambda: near(js("v.volume"), 0.3 ** 3 * 0.5)), js("v.volume"))
js("window.NORM=1; mp.setVolume(mp.getVolume())")
p.volume_step(5)
spin(200)
check("a step is five even percent", p.volume == 0.35 and near(js("v.volume"), 0.35 ** 3), p.volume)
p.set_volume(0)
spin(200)
check("zero is silent", js("v.volume") == 0)
p.set_volume(0.3)
spin(200)
js("Object.assign(S,{t:257.8})")
spin(600)
js("Object.assign(S,{id:'t2',len:300,t:258.3,dur:574})")
until(lambda: p.video_id == "t2")
spin(500)
check("gapless: second song starts at zero with its own length", p.duration == 300 and p.position() < 2, (p.position(), p.duration))
js("Object.assign(S,{t:557.9})")
spin(600)
js("Object.assign(S,{id:'t3',len:200,t:558.2,dur:774})")
until(lambda: p.video_id == "t3")
spin(500)
check("gapless: third song too", p.duration == 200 and p.position() < 2, (p.position(), p.duration))
p.seek(50)
spin(200)
check("gapless: seeking lands inside the current song", js("seeks[seeks.length-1]") == 608, js("seeks.join()"))
js("Object.assign(S,{id:'t4',len:100,t:0.2,dur:100})")
until(lambda: p.video_id == "t4")
spin(500)
check("a fresh media clock is left alone", p.duration == 100 and p.position() < 2, (p.position(), p.duration))
p.toggle()
check("play works even if the page's buttons are gone", until(lambda: js("S.paused") is False, 2000))
p.set_volume(0.55)
spin(800)
page.triggerAction(page.WebAction.Reload)
spin(1000)
js("v.dispatchEvent(new Event('loadstart'))")
check("a reload keeps the current volume, not the one from startup",
      until(lambda: near(js("v.volume"), 0.55 ** 3), 4000), js("v.volume"))
a._launch_guard = True
a.bridge.report(json.dumps({"t": "input"}))
check("a click in the page ends the autoplay guard", a._launch_guard is False)
a.bridge.report(json.dumps({"t": "volume", "v": 0.7}))
check("volume set in the page is kept", abs(a.settings["volume_level"] - 0.7) < 0.01)
p.playing = True
page.url = lambda: QUrl("https://music.youtube.com/")
a.bridge._last_msg = time.monotonic() - 70
a.bridge._check()
check("a frozen page is reported", a.bridge._stalled and a.window.banner.isVisible())
a.bridge.report("{}")
check("…and the message goes away when it recovers", not a.window.banner.isVisible())

check("no unhandled errors", not errors, errors[:2])
print("\n%d failure(s)" % len(failures), flush=True)
os._exit(1 if failures else 0)
