import json
import logging
import math
import os
import time
import logging.handlers
import sys
from pathlib import Path

from PyQt6.QtCore import QObject, Qt, QTimer, QUrl
from PyQt6.QtGui import QColor, QDesktopServices, QGuiApplication, QIcon
from PyQt6.QtNetwork import QNetworkInformation
from PyQt6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from . import DESKTOP_ID, APP_NAME, YTM_HOME, __version__, gdbus, paths
from .art import ArtCache, dominant_color
from .bridge import Bridge
from .control import ControlService
from .exports import StatusExporter
from .lyrics import LyricsProvider
from .mpris import Mpris
from .notify import Notifier
from .player import REPEAT_MODES, Player
from .scrobble import Scrobbler
from .settings import Settings
from .sleep import SleepTimer
from .theme import build_css
from .ui.mainwindow import MainWindow
from .ui.miniplayer import MiniPlayer
from .ui.settingsdialog import SettingsDialog
from .ui.tray import Tray
from .ui.widgets import DEFAULT_ACCENT
from .web import CadencePage, StyleInjector, make_profile

log = logging.getLogger("cadence")
ICON_SVG = Path(__file__).resolve().parent / "assets" / "cadence.svg"


def _log_uncaught(exc_type, exc, tb):
    logging.getLogger("cadence").critical("uncaught exception", exc_info=(exc_type, exc, tb))


def setup_logging(debug: bool):
    sys.excepthook = _log_uncaught
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        paths.CACHE.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(paths.LOG_FILE, maxBytes=512_000, backupCount=1)
        fh.setFormatter(fmt)
        root.addHandler(fh)
    except OSError:
        pass
    if debug or sys.stderr.isatty():
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)


RETRY_SECONDS = (5, 10, 20, 40, 60)
_YT_HOSTS = ("music.youtube.com", "www.youtube.com", "youtube.com", "m.youtube.com")


def normalise_url(raw: str) -> QUrl | None:
    raw = raw.strip()
    if raw.lower().startswith(_YT_HOSTS + ("youtu.be",)):
        raw = "https://" + raw
    u = QUrl(raw)
    host = u.host().lower()
    if u.scheme() not in ("https", "http"):
        return None
    parts = [x for x in u.path().split("/") if x]
    if host == "youtu.be":
        return QUrl("https://music.youtube.com/watch?v=" + parts[0]) if parts else None
    if host in _YT_HOSTS:
        if len(parts) == 2 and parts[0] in ("shorts", "live", "embed"):
            return QUrl("https://music.youtube.com/watch?v=" + parts[1])
        u.setScheme("https")
        u.setHost("music.youtube.com")
        return u
    return None


class CadenceApp(QObject):
    def __init__(self, qapp: QApplication, debug=False, hidden=False, open_url=None):
        super().__init__()
        self.qapp = qapp
        self.debug = debug
        self.quitting = False
        paths.ensure_dirs()
        self.settings = Settings()
        if self.settings["debug"]:
            self.debug = True
        setup_logging(self.debug)
        log.info("Cadence %s starting", __version__)

        self.icon = QIcon.fromTheme(DESKTOP_ID, QIcon(str(ICON_SVG)))
        qapp.setWindowIcon(self.icon)
        self.accent = QColor(DEFAULT_ACCENT)
        self.player = Player(self)
        self.profile = make_profile(self)
        self.page = CadencePage(self.profile, self)
        self.bridge = Bridge(self.page, self.player, self.settings, self)
        self.style = StyleInjector(self.page, self)
        self.art = ArtCache(self)
        self.lyrics = LyricsProvider(self)
        self.sleep = SleepTimer(self.player, self)
        self.exports = StatusExporter(self.player, self.settings, self)
        self.scrobbler = Scrobbler(self.player, self.settings, self)
        self.notifier = Notifier(self._notification_action, self)
        self._art_url = ""
        self._art_path = ""
        self._art_img = None
        self._pending_notify = None
        self._settings_dialog = None
        self.tray = None
        self._launch_guard = not open_url
        self._lyrics_due = False
        self._failed_url = None
        self._retries = 0
        self._crashes = []
        self._retry_timer = QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.timeout.connect(self._retry_load)
        self.exports.clear()

        self.apply_theme()
        self.window = MainWindow(self)
        self.mini = MiniPlayer(self)

        # At login the panel may appear after we do, so keep looking for a tray for a while.
        self._tray_until = time.monotonic() + 180
        self._tray_timer = QTimer(self)
        self._tray_timer.setInterval(1000)
        self._tray_timer.timeout.connect(self._try_tray)
        if not self._try_tray():
            self._tray_timer.start()

        self.mpris = Mpris(self.player, self.show_window, self.quit, self.open_url, self)
        try:
            self.mpris.start()
        except Exception:  # noqa: BLE001
            log.exception("MPRIS failed to start")
        self.control = ControlService(self)
        try:
            self.control.start()
        except Exception:  # noqa: BLE001
            log.exception("control service failed to start")

        self._wire()
        start = None
        if open_url:
            start = normalise_url(open_url)
            if start is None:
                self._bad_link()
        if start is None:
            start = self._restore_url()
        self.page.load(start)
        qapp.aboutToQuit.connect(self._cleanup)
        if hidden:
            QTimer.singleShot(20000, self._show_if_stranded)
        else:
            self.window.show()
        if self.settings["lyrics_panel"] and self.settings["lyrics_enabled"]:
            self.window.set_lyrics_visible(True)

    @staticmethod
    def _tray_host():
        """Qt caches its first answer about the tray, so only ask it once a host exists."""
        if QGuiApplication.platformName() != "xcb" and not gdbus.name_has_owner("org.kde.StatusNotifierWatcher"):
            return False
        return QSystemTrayIcon.isSystemTrayAvailable()

    def _try_tray(self):
        if self.tray is None and self._tray_host():
            self.tray = Tray(self, self.icon)
            self.tray.show()
        if self.tray is not None or time.monotonic() > self._tray_until:
            self._tray_timer.stop()
        return self.tray is not None

    def can_hide(self):
        """Is there a tray icon to come back from?"""
        return self.tray is not None and self.tray.isVisible() and self._tray_host()

    def _show_if_stranded(self):
        if not self.can_hide() and not self.window.isVisible() and not self.mini.isVisible():
            log.info("started hidden but there is no tray; showing the window")
            self.show_window()

    def _bad_link(self):
        self.window.show_banner("That link isn't a YouTube or YouTube Music address, so Cadence can't open it.", 8000)

    def _restore_url(self) -> QUrl:
        last = self.settings["last_url"]
        if self.settings["restore_last"] and last:
            u = QUrl(last)
            if u.scheme() == "https" and u.host() == "music.youtube.com" and not u.path().startswith("/watch"):
                return u
        return QUrl(YTM_HOME)

    def _wire(self):
        p = self.player
        p.playingChanged.connect(self._guard_autoplay)
        p.command.connect(self._user_command)
        p.trackChanged.connect(self._on_track)
        p.metadataChanged.connect(self._on_metadata)
        self.art.ready.connect(self._art_ready)
        self.art.failed.connect(self._art_failed)
        p.userVolume.connect(lambda v: self.settings.set("volume_level", round(v, 3), later=True))
        self.page.urlChanged.connect(self._url_changed)
        self.page.loadStarted.connect(self.bridge.page_loaded)
        self.page.loadFinished.connect(self._load_finished)
        self.page.renderProcessTerminated.connect(self._render_died)
        self.lyrics.loading.connect(lambda vid: [v.set_loading() for v in self._lyric_views()])
        for v in self._lyric_views():
            v.offsetChanged.connect(self._lyric_offset_changed)
            v.openWebLyrics.connect(self._web_lyrics)
            v.retry.connect(self.fetch_lyrics)
            v.openSettings.connect(self.open_settings)
        self.lyrics.loaded.connect(self._lyrics_loaded)
        self.settings.changed.connect(self._setting_changed)
        self._bridge_timer = QTimer(self)
        self._bridge_timer.setSingleShot(True)
        self._bridge_timer.setInterval(30000)
        self._bridge_timer.timeout.connect(self._bridge_timeout)
        self.bridge.connectedChanged.connect(self._bridge_connected)
        self.bridge.userInput.connect(self._end_launch_guard)
        self.bridge.stalled.connect(lambda: self.window.show_banner(
            "YouTube Music stopped responding.", action="Reload", fn=self.reload))
        self._lyrics_timer = QTimer(self)
        self._lyrics_timer.setSingleShot(True)
        self._lyrics_timer.setInterval(5000)
        self._lyrics_timer.timeout.connect(lambda: self.fetch_lyrics(wait=False))
        if QNetworkInformation.loadDefaultBackend():
            QNetworkInformation.instance().reachabilityChanged.connect(self._reachability)

    def _end_launch_guard(self):
        self._launch_guard = False

    def _user_command(self, name, arg=None):
        if name in ("play", "toggle", "next", "prev", "seek"):
            self._launch_guard = False

    def _guard_autoplay(self, playing):
        """YouTube Music resumes the last queue by itself on load; start paused unless told otherwise."""
        if playing and self._launch_guard and not self.settings["resume_playing"]:
            self._launch_guard = False
            log.info("page autoplayed on launch; pausing")
            self.player.pause()

    def _cleanup(self):
        self.settings.flush()
        self.exports.clear()
        if self.tray:
            self.tray.hide()
        self.window.view.setPage(None)
        self.page.deleteLater()

    def _setting_changed(self, key):
        if key in ("hide_web_logo", "native_bar"):
            self.apply_theme()

    def _url_changed(self, url: QUrl):
        if url.host() == "music.youtube.com":
            self.settings.set("last_url", url.toString(), later=True)

    def _load_finished(self, ok):
        host = self.page.url().host()
        if ok and host:
            self._failed_url = None
            self._retries = 0
            self._retry_timer.stop()
        if ok and host == "music.youtube.com":
            self._bridge_timer.start()

    def load_failed(self, url: QUrl):
        """Called when a page couldn't be fetched; keeps trying so a slow network at login sorts itself out."""
        self._failed_url = QUrl(url) if url.host() else QUrl(YTM_HOME)
        delay = RETRY_SECONDS[min(self._retries, len(RETRY_SECONDS) - 1)]
        self._retries += 1
        log.info("could not load %s; retrying in %ds", self._failed_url.host(), delay)
        self._retry_timer.start(delay * 1000)

    def _retry_load(self):
        if self._failed_url is not None and not self.page.url().host():
            self.page.load(self._failed_url)

    def _reachability(self, reach):
        if reach == QNetworkInformation.Reachability.Online and self._failed_url is not None:
            self._retry_timer.start(1000)

    def _bridge_connected(self, ok):
        self._bridge_timer.stop()
        self.window.show_banner("")
        if self._launch_guard:
            QTimer.singleShot(30000, self._end_launch_guard)

    def _bridge_timeout(self):
        if self.page.url().host() == "music.youtube.com" and not self.bridge._connected:
            self.window.show_banner(
                "Cadence can't connect to the player on this page, so the bottom bar and media keys won't work. "
                "Reloading usually fixes it.", action="Reload", fn=self.reload)
            log.warning("bridge never connected on %s", self.page.url().toString())

    def _render_died(self, status, code):
        log.error("web renderer died: %s (%s)", status, code)
        if self.quitting:
            return
        self.player.reset()
        now = time.monotonic()
        self._crashes = [t for t in self._crashes if now - t < 120] + [now]
        if len(self._crashes) > 3:
            self.window.show_banner("YouTube Music keeps crashing. If trying again doesn't help, restart Cadence.",
                                    action="Try again", fn=self.reload)
            return
        QTimer.singleShot(600 * len(self._crashes), self.reload)

    def apply_theme(self):
        css = build_css(self.settings, self.accent)
        self.style.set_css(css)

    def refresh_accent(self):
        if self.settings["auto_accent"] and self._art_img is not None and not self._art_img.isNull():
            self.accent = dominant_color(self._art_img)
        else:
            self.accent = QColor(DEFAULT_ACCENT)
        self.window.bar.set_accent(self.accent)
        self.mini.set_accent(self.accent)
        self.window.lyrics.set_accent(self.accent)
        self.window.loadbar.set_accent(self.accent)
        for v in self._lyric_views()[:1]:
            v.set_image(self._art_img)
        self.apply_theme()

    def _on_track(self):
        p = self.player
        pos, dur = p.prev_end
        name, t = p.last_cmd
        log.info("track changed -> %r | prev ended at %.0f/%.0fs | last command %r %.1fs ago",
                 p.title[:50], pos, dur, name, time.monotonic() - t if t else -1)
        self._request_art()
        if not p.is_ad and p.title:
            if self.settings["notifications"] and (
                    not self.settings["notify_only_unfocused"] or not self.window.isActiveWindow()):
                self._pending_notify = (p.video_id, p.display_title, p.artist, p.album)
                QTimer.singleShot(1300, self._flush_notify)
            self._apply_lyric_offset()
        if self.window.lyrics.isVisible() or self.mini.lyr.isVisible():
            self.fetch_lyrics()

    def _on_metadata(self):
        self._request_art()
        if self._lyrics_due and self.player.title and self.player.duration > 0:
            self.fetch_lyrics()

    def _request_art(self):
        url = self.player.art_url
        if url == self._art_url:
            if self._art_path:
                self.mpris.set_art(self.player.video_id, self._art_path)
            return
        self._art_url = url
        self._art_path = ""
        if not url:
            self._clear_art()
            return
        self.art.request(url)

    def _clear_art(self):
        self._art_img = None
        self._art_path = ""
        self.window.bar.set_image(None)
        self.mini.set_image(None)
        self.window.lyrics.set_image(None)
        self.exports.set_cover("")
        self.refresh_accent()

    def _art_failed(self, url):
        if url == self._art_url:
            self._clear_art()
            self._art_url = ""

    def _art_ready(self, url, img, path):
        if url != self._art_url:
            return
        self._art_img = img
        self.window.bar.set_image(img)
        self.mini.set_image(img)
        self.refresh_accent()
        self.mpris.set_art(self.player.video_id, path)
        self.exports.set_cover(path)
        ArtCache.publish_cover(path)
        self._art_path = path
        self._flush_notify()

    def _flush_notify(self):
        pn = self._pending_notify
        if not pn or pn[0] != self.player.video_id:
            return
        self._pending_notify = None
        self.notifier.track(pn[1], pn[2], pn[3], self._art_path)

    def _notification_action(self, key):
        if key == "next":
            self.player.next()
        elif key == "prev":
            self.player.prev()

    def _lyric_views(self):
        return [self.window.lyrics, self.mini.lyr]

    def _offsets_file(self):
        return paths.CONFIG / "lyrics_offsets.json"

    def _apply_lyric_offset(self):
        try:
            offs = json.loads(self._offsets_file().read_text())
        except (OSError, ValueError):
            offs = {}
        v = offs.get(self.player.video_id, 0.0) if isinstance(offs, dict) else 0.0
        v = float(v) if isinstance(v, (int, float)) and math.isfinite(v) else 0.0
        for view in self._lyric_views():
            view.set_user_offset(v)

    def _lyric_offset_changed(self, v):
        for view in self._lyric_views():
            view.set_user_offset(v)
        f = self._offsets_file()
        try:
            offs = json.loads(f.read_text())
            if not isinstance(offs, dict):
                offs = {}
        except (OSError, ValueError):
            offs = {}
        vid = self.player.video_id
        if vid:
            if abs(v) < 0.001:
                offs.pop(vid, None)
            else:
                offs[vid] = round(v, 2)
            try:
                f.write_text(json.dumps(offs))
            except OSError:
                pass

    def fetch_lyrics(self, wait=True):
        p = self.player
        self._lyrics_due = False
        self._lyrics_timer.stop()
        if not self.settings["lyrics_enabled"]:
            for v in self._lyric_views():
                v.set_message("Lyrics are turned off.", action="settings")
            return
        if p.is_ad or not p.available:
            self.lyrics.cancel()
            for v in self._lyric_views():
                v.set_message("Lyrics are back after the ad." if p.is_ad else "Play something to see its lyrics.")
            return
        if wait and not (p.title and p.duration > 0):
            # The length picks the right version of a song, and it often arrives a moment after the title.
            self.lyrics.cancel()
            self._lyrics_due = True
            self._lyrics_timer.start()
            for v in self._lyric_views():
                v.set_loading()
            return
        if not p.title:
            for v in self._lyric_views():
                v.set_message("No lyrics found for this track.", True)
            return
        self.lyrics.fetch(p.video_id, p.title, p.artist, p.album, p.duration)

    def _lyrics_loaded(self, vid, res):
        if vid == self.player.video_id:
            for v in self._lyric_views():
                v.set_result(res)

    def web_nav(self, index):
        if self.page.url().host() != "music.youtube.com":
            self.page.load(QUrl(YTM_HOME))
        else:
            self.bridge.run("nav", index)

    def web_history(self, step):
        """Chromium's own Back skips pages that weren't opened by a click inside the page, such as those from our
        Home, Explore and Library buttons. The page's history has them all."""
        if self.page.url().host():
            self.bridge.eval("history.go(%d)" % step)
        elif step < 0:
            self.window.view.back()
        else:
            self.window.view.forward()

    def web_tab(self, tab):
        self.bridge.run("playerPage", tab)

    def _web_lyrics(self):
        self.show_window()
        self.web_tab(1)

    def focus_search(self):
        self.show_window()
        self.window.view.setFocus()
        self.bridge.run("focusSearch")

    def reload(self):
        if not self.page.url().host():
            self.page.load(self._failed_url or QUrl(YTM_HOME))
        else:
            self.page.triggerAction(CadencePage.WebAction.Reload)

    def set_zoom(self, z):
        z = round(max(0.5, min(3.0, z)), 2)
        self.window.view.setZoomFactor(z)
        self.settings.set("zoom", z, later=True)

    def clear_cache(self):
        self.profile.clearHttpCache()

    def sign_out(self):
        self.profile.cookieStore().deleteAllCookies()
        self.profile.clearHttpCache()
        self.page.load(QUrl(YTM_HOME))

    def open_path(self, path):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def open_url(self, raw):
        u = normalise_url(raw)
        if u is None:
            log.warning("refused to open %r", raw[:100])
            self._bad_link()
            self.show_window()
            return False
        self._launch_guard = False
        self.page.load(u)
        self.show_window()
        return True

    def about(self):
        QMessageBox.about(
            self.window, "About " + APP_NAME,
            "<b>%s %s</b><br>YouTube Music for Linux, in a native Qt shell.<br><br>"
            "Unofficial; not affiliated with Google or YouTube." % (APP_NAME, __version__))

    def open_settings(self):
        d = self._settings_dialog
        if d is None or not d.isVisible():
            if d is not None:
                d.deleteLater()
            d = self._settings_dialog = SettingsDialog(self, self.window)
        d.show()
        d.raise_()
        d.activateWindow()

    def show_window(self, token=""):
        w = self.window
        if token:
            # Wayland only lets a window take focus with the launcher's token; Qt reads it from here.
            os.environ["XDG_ACTIVATION_TOKEN"] = token
        if w.isMinimized():
            w.setWindowState(w.windowState() & ~Qt.WindowState.WindowMinimized)
        w.show()
        w.raise_()
        w.activateWindow()

    def toggle_window(self):
        w = self.window
        if w.isVisible() and not w.isMinimized() and w.isActiveWindow():
            w.hide()
        else:
            self.show_window()

    def toggle_mini(self):
        if self.mini.isVisible():
            self.mini.hide()
        else:
            self.mini.show()
            self.mini.raise_()

    def quit(self):
        if self.quitting:
            return
        self.quitting = True
        self.window.close()
        self.qapp.quit()

    @staticmethod
    def _rel(arg: str, current: float):
        arg = arg.strip().rstrip("%")
        v = float(arg)
        if not math.isfinite(v):
            raise ValueError("not a usable number: %s" % arg)
        return current + v if arg[:1] in ("+", "-") else v

    def handle_command(self, name: str, arg: str = "") -> str:
        p = self.player
        name = name.strip().lower()
        try:
            if name in ("play",):
                p.play()
            elif name in ("pause",):
                p.pause()
            elif name in ("toggle", "play-pause", "playpause"):
                p.toggle()
            elif name == "stop":
                p.stop()
            elif name in ("next",):
                p.next()
            elif name in ("prev", "previous"):
                p.prev()
            elif name == "like":
                p.toggle_like()
            elif name == "dislike":
                p.toggle_dislike()
            elif name == "shuffle":
                p.toggle_shuffle()
            elif name == "repeat":
                mode = arg.strip().upper()
                if mode and mode not in REPEAT_MODES:
                    return "error: repeat takes none, all or one"
                p.set_repeat(mode) if mode else p.cycle_repeat()
            elif name == "mute":
                p.toggle_mute()
            elif name == "volume":
                if not arg:
                    return str(round(p.volume * 100))
                p.set_volume(self._rel(arg, p.volume * 100) / 100.0)
            elif name == "seek":
                p.seek(self._rel(arg, p.position()))
            elif name == "show":
                self.show_window()
            elif name == "hide":
                self.window.hide()
            elif name in ("toggle-window", "window"):
                self.toggle_window()
            elif name == "mini":
                self.toggle_mini()
            elif name in ("maximize", "maximise"):
                self.window.toggle_maximized()
            elif name == "lyrics":
                self.window.bar.lyrics_btn.toggle()
            elif name == "settings":
                self.open_settings()
            elif name == "reload":
                self.reload()
            elif name == "search":
                self.focus_search()
            elif name == "sleep":
                a = arg.strip().lower()
                if a in ("", "off", "cancel"):
                    self.sleep.cancel()
                elif a in ("track", "end"):
                    self.sleep.start_end_of_track()
                else:
                    minutes = float(a)
                    if not 0 < minutes <= 24 * 60:
                        return "error: sleep takes 1 to 1440 minutes, 'track' or 'off'"
                    self.sleep.start(minutes)
            elif name == "open":
                if not self.open_url(arg):
                    return "error: not a YouTube or YouTube Music link"
            elif name == "quit":
                QTimer.singleShot(0, self.quit)
            elif name == "status":
                return json.dumps(p.status())
            else:
                return "error: unknown command %r" % name
        except (ValueError, TypeError) as e:
            return "error: %s" % e
        return "ok"
