"""How the controls behave: small windows, ads, keyboard, messages, settings. No network or account.
Run: dbus-run-session -- python3 tests/test_ui.py"""
import os
import sys
import tempfile
import time

HOME = tempfile.mkdtemp(prefix="cadence-ui-")
os.environ.update(CADENCE_HOME=HOME, CADENCE_MPRIS_ID="cadence_ui", CADENCE_BUS_SUFFIX="Ui",
                  QT_QPA_PLATFORM="offscreen", XDG_CONFIG_HOME=HOME + "/xdg",
                  QTWEBENGINE_CHROMIUM_FLAGS="--mute-audio --proxy-server=127.0.0.1:9")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PyQt6 import QtWebEngineWidgets  # noqa: F401,E402
from PyQt6.QtCore import QPoint, Qt, QTimer, QUrl  # noqa: E402
from PyQt6.QtGui import QColor, QPalette  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QCheckBox, QSpinBox  # noqa: E402

qapp = QApplication(["cadence-ui"])
qapp.setQuitOnLastWindowClosed(False)
from cadence import app as appmod, web as webmod  # noqa: E402
from cadence.ui import widgets  # noqa: E402

failures = []
errors = []
sys.excepthook = lambda *a: errors.append(a)
appmod.setup_logging = lambda debug: None
webmod.CadencePage.load = lambda self, u: None
LEFT = Qt.MouseButton.LeftButton


def check(name, cond, extra=""):
    print(("ok   " if cond else "FAIL ") + name + (" %s" % (extra,) if (extra and not cond) else ""), flush=True)
    if not cond:
        failures.append(name)


def spin(ms):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        qapp.processEvents()
        time.sleep(0.005)


a = appmod.CadenceApp(qapp)
w, bar, p = a.window, a.window.bar, a.player
song = dict(videoId="one", title="Midnight Cadence", artist="Artist", duration=200, pos=50, playing=False, volume=0.5,
            like="LIKE", repeat="NONE", shuffle=False)
sent = []
p.command.connect(lambda n, x=None: sent.append((n, x)))
spin(200)

check("no button grabs the keyboard at start", not isinstance(w.focusWidget(), (widgets.IconButton, widgets.KeyFocus)),
      w.focusWidget())
check("nothing playing: play and cover are off", not bar.play.isEnabled() and not bar.art.isEnabled())

# --- sizes
p.apply_state(song)
for width in (760, 899, 900, 1099, 1100, 1280, 1900, 3440):
    w.resize(width, 700)
    spin(60)
    mid = bar.play.mapTo(bar, QPoint(bar.play.width() // 2, 0)).x()
    kids = [x for x in (bar.like, bar.dislike, bar.shuffle, bar.prev, bar.play, bar.next, bar.repeat, bar.sleep_btn,
                        bar.queue_btn, bar.lyrics_btn, bar.mini_btn, bar.vol_btn, bar.vol) if x.isVisible()]
    boxes = sorted((x.mapTo(bar, QPoint(0, 0)).x(), x.width()) for x in kids)
    apart = all(x1 + w1 <= x2 for (x1, w1), (x2, _) in zip(boxes, boxes[1:]))
    check("%d px: buttons don't overlap or leave the bar" % width,
          bar.width() == width and apart and boxes[-1][0] + boxes[-1][1] <= width - 12, (bar.width(), boxes))
    check("%d px: play stays in the middle" % width, abs(mid - width / 2) <= 2, mid)
    check("%d px: a normal title fits" % width, bar.title.width() >= 110, bar.title.width())
w.resize(760, 600)
a.sleep.start(30)
spin(60)
check("a running sleep timer shows, even in a small window",
      bar.sleep_btn.isVisible() and "left" in bar.sleep_btn.toolTip())
a.sleep.cancel()
spin(60)
check("…and goes away again", not bar.sleep_btn.isVisible() and bar.mini_btn.isVisible())
w.set_lyrics_visible(True)
spin(500)
check("lyrics leave most of a small window to the page", w.lyrics.width() <= w.width() * 0.4, w.lyrics.width())
w.resize(1280, 800)
spin(100)
check("lyrics widen with the window", w.lyrics.width() == 400, w.lyrics.width())
w.bar.lyrics_btn.click()
w.bar.lyrics_btn.click()
w.bar.lyrics_btn.click()
spin(500)
check("quick repeated lyrics clicks end up right", not w.lyrics.isVisible() and not bar.lyrics_btn.isChecked())

# --- ads
p.apply_state(dict(song, isAd=True))
check("an ad can't be liked", not bar.like.isEnabled() and not a.mini.like.isEnabled() and bar.like._glyph == "heart")
check("an ad isn't credited to the artist", "Artist" not in bar.artist.text() + a.mini.artist.text())
p.apply_state(song)
check("the like comes back with the song", bar.like.isEnabled() and bar.like._glyph == "heart-fill")

# --- keyboard
sent.clear()
QTest.keyClick(bar.seek, Qt.Key.Key_Right)
check("arrow keys seek", sent and sent[-1][0] == "seek" and abs(sent[-1][1] - 55) < 1.5, sent)
before = p.volume
QTest.keyClick(bar.vol, Qt.Key.Key_Down)
check("arrow keys change the volume", abs(before - p.volume - 0.05) < 0.011, p.volume)
bar.next.setFocus(Qt.FocusReason.TabFocusReason)
sent.clear()
QTest.keyClick(bar.next, Qt.Key.Key_Space)
check("buttons work from the keyboard", [n for n, _ in sent] == ["next"], sent)
unnamed = [type(x).__name__ for x in w.findChildren(widgets.IconButton) + a.mini.findChildren(widgets.IconButton)
           if not x.accessibleName()]
check("every icon button has a name for screen readers", not unnamed, unnamed)

# --- title bar buttons on the page (both of YouTube's layouts, wide and narrow)
FAKE = """<!doctype html><body>
<ytmusic-guide-entry-renderer id=g0>a</ytmusic-guide-entry-renderer>
<ytmusic-guide-entry-renderer id=g1>b</ytmusic-guide-entry-renderer>
<ytmusic-guide-entry-renderer id=g2>c</ytmusic-guide-entry-renderer>
<ytmusic-search-box %(narrow)s><yt-icon-button class=search-button><button id=sb>s</button></yt-icon-button>
<input id=in style="%(style)s"></ytmusic-search-box>
<ytmusic-player-page id=pp>%(min)s</ytmusic-player-page>%(player)s
<script>window.nav=[];window.sbn=0;const pp=document.getElementById('pp');
['home','explore','library_landing'].forEach((n,i)=>{const g=document.getElementById('g'+(2-i));
g.data={navigationEndpoint:{browseEndpoint:{browseId:'FEmusic_'+n}}};g.onclick=()=>nav.push(n)});
document.getElementById('sb').onclick=()=>{window.sbn++;const b=document.querySelector('ytmusic-search-box');
b.toggleAttribute('opened');document.getElementById('in').style.display=b.hasAttribute('opened')?'inline':'none'};
document.querySelectorAll('.flip').forEach(e=>e.onclick=()=>pp.toggleAttribute('player-page-open'));</script>"""
OLD = dict(min="", player="<ytmusic-player-bar><yt-icon-button class=toggle-player-page-button>"
           "<button class=flip>t</button></yt-icon-button></ytmusic-player-bar>")
NEW = dict(min="<yt-icon-button class=player-minimize-button><button class=flip>m</button></yt-icon-button>",
           player="<ytmusic-miniplayer><ytmusic-track-info class=flip>i</ytmusic-track-info></ytmusic-miniplayer>")


def js(code):
    out = []
    a.page.runJavaScript(code, out.append)
    end = time.monotonic() + 4
    while not out and time.monotonic() < end:
        spin(10)
    return out[0] if out else None


def is_open():
    return js("document.getElementById('pp').hasAttribute('player-page-open')")


b_now, b_search = w.titlebar._right[0], w.titlebar._right[1]
for name, layout, narrow in (("old layout", OLD, False), ("new layout", NEW, True)):
    a.page.setHtml(FAKE % dict(layout, narrow="is-mobile-view" if narrow else "",
                               style="display:none" if narrow else ""), QUrl("https://music.youtube.com/"))
    spin(900)
    p.apply_state(song)
    QTest.mouseClick(b_search, LEFT)
    spin(300)
    check("search button puts the cursor in the box (%s)" % name, js("document.activeElement.id") == "in")
    QTest.mouseClick(b_search, LEFT)
    spin(300)
    check("…and pressing it again keeps it there (%s)" % name,
          js("document.activeElement.id") == "in" and js("sbn") == int(narrow), js("sbn"))
    p.apply_state(song)
    QTest.mouseClick(b_now, LEFT)
    spin(150)
    check("now playing opens (%s)" % name, is_open())
    p.apply_state(song)
    QTest.mouseClick(b_now, LEFT)
    spin(700)
    check("…and closes when pressed again (%s)" % name, is_open() is False)
    for t in w.titlebar.tabs:
        QTest.mouseClick(t, LEFT)
    spin(150)
    check("page buttons find their page (%s)" % name,
          js("nav.join()") == "home,explore,library_landing", js("nav.join()"))
b_back, b_fwd = [x for x in w.titlebar.findChildren(widgets.IconButton) if x.accessibleName() in ("Back", "Forward")]
b_back.setEnabled(True)
b_fwd.setEnabled(True)
w.a_back.setEnabled(True)
w.a_fwd.setEnabled(True)
ran, real_eval = [], a.bridge.eval
a.bridge.eval = lambda code, callback=None: ran.append(code)
QTest.mouseClick(b_back, LEFT)
QTest.mouseClick(b_fwd, LEFT)
a.bridge.eval = real_eval
check("back and forward use the page's own history", ran == ["history.go(-1)", "history.go(1)"], ran)
a.page.setHtml("")
spin(500)
p.reset()
check("now playing is off when nothing plays", not b_now.isEnabled())
p.apply_state(song)
menu = w.titlebar.menu_btn.menu()
seen = []
QTimer.singleShot(300, lambda: (seen.append(menu.isVisible()), menu.close()))
QTest.mousePress(w.titlebar.menu_btn, LEFT)
spin(500)
check("the menu button opens the menu", seen == [True], seen)

# --- title bar
page = {"u": "https://music.youtube.com/"}
a.page.url = lambda: QUrl(page["u"])
for url, want in (("https://music.youtube.com/", 0), ("https://music.youtube.com/explore", 1),
                  ("https://music.youtube.com/library/songs", 2), ("https://music.youtube.com/watch?v=x", -1),
                  ("https://accounts.google.com/", -1), ("about:blank", -1)):
    page["u"] = url
    w._nav_state()
    got = [i for i, t in enumerate(w.titlebar.tabs) if t._current]
    check("%s marks the right page" % url, got == ([want] if want >= 0 else []), got)

# --- messages
did = []
w.show_banner("Something broke.", action="Fix it", fn=lambda: did.append(1))
check("a message offers its fix", w.banner.isVisible() and w.banner.button.text() == "Fix it")
QTest.mouseClick(w.banner.button, LEFT)
check("…which runs once and closes it", did == [1] and not w.banner.isVisible())
w.show_banner("Just so you know.")
check("no button without a fix", w.banner.isVisible() and not w.banner.button.isVisible())
QTest.mouseClick(w.banner.close_btn, LEFT)
check("a message can be dismissed", not w.banner.isVisible())

# --- lyrics messages
tabs, fetched = [], []
a.web_tab = tabs.append
a.lyrics.fetch = lambda *x: fetched.append(x)
a.toggle_mini()
a.mini.set_lyrics(True)
spin(400)
fetched.clear()
a.mini.lyr.set_result(None)
check("lyrics offline offers another try", not a.mini.lyr.act_btn.isHidden())
a.mini.lyr.act_btn.click()
check("…and it fetches again", len(fetched) == 1, fetched)
a.mini.lyr.web_btn.click()
check("YouTube Music's lyrics open from the mini player too", tabs == [1], tabs)
a.settings["lyrics_enabled"] = False
a.fetch_lyrics()
check("lyrics turned off leads to the settings", a.mini.lyr.act_btn.text() == "Open settings")

# --- settings
a.open_settings()
d = a._settings_dialog
boxes = {b.text(): b for b in d.findChildren(QCheckBox)}
spins = {s.accessibleName(): s for s in d.findChildren(QSpinBox)}
sub, top = boxes["Only while I'm using another window"], boxes["Show each new song in a notification"]
top.setChecked(False)
check("an option is off limits while the one above it is off", not sub.isEnabled() and not a.settings["notifications"])
top.setChecked(True)
check("…and usable again after", sub.isEnabled())
spins["Page zoom"].setValue(130)
check("zoom is set in percent", abs(w.view.zoomFactor() - 1.3) < 0.001 and abs(a.settings["zoom"] - 1.3) < 0.001)
a.set_zoom(0.9)
check("zoom shortcuts show in settings", spins["Page zoom"].value() == 90)
fetched.clear()
boxes["Show lyrics that follow the song"].setChecked(True)
check("turning lyrics on takes effect at once", len(fetched) == 1, fetched)
d.close()
a.open_settings()
spin(100)
a.set_zoom(1.0)
check("reopened settings follow too",
      {s.accessibleName(): s for s in a._settings_dialog.findChildren(QSpinBox)}["Page zoom"].value() == 100)

# --- light theme and motion
pal = qapp.palette()
pal.setColor(pal.ColorRole.Window, Qt.GlobalColor.white)
bar.setPalette(pal)
check("the album colour is darkened on a light theme", widgets.ink(widgets.DEFAULT_ACCENT, bar).lightnessF() < 0.6)
light = QPalette(QColor("#f2f2f2"))
qapp.setPalette(light)
spin(100)
stale = [x.text() for x in (bar.artist, bar.pos_lbl, bar.vol_lbl, w.titlebar.title, a.mini.artist)
         if x.palette().windowText().color().lightnessF() > 0.3]
check("grey text follows a switch to a light theme", not stale, stale)
os.makedirs(HOME + "/xdg", exist_ok=True)
with open(HOME + "/xdg/kdeglobals", "w") as f:
    f.write("[General]\nAnimationDurationFactor=2\n[KDE]\nAnimationDurationFactor=0\n")
widgets._motion_factor.cache_clear()
check("Plasma's 'no animations' is respected", widgets.motion(260) == 0)
w.set_lyrics_visible(True)
check("…and panels still open", w.lyrics.isVisible() and w.lyrics.width() == 400, w.lyrics.width())
w.set_lyrics_visible(False)
check("…and close", not w.lyrics.isVisible())
a.mini.set_lyrics(False)
small = a.mini.height()
a.mini.set_lyrics(True)
check("…in the mini player too", a.mini.lyr.isVisible() and a.mini.height() > small + 200, (small, a.mini.height()))

check("no unhandled errors", not errors, errors[:2])
print("\n%d failure(s)" % len(failures), flush=True)
os._exit(1 if failures else 0)
