import html

from PyQt6.QtCore import QByteArray, QEasingCurve, QEvent, QPoint, QRect, Qt, QTimer, QUrl, QVariantAnimation
from PyQt6.QtGui import QAction, QColor, QKeySequence, QPainter, QShortcut
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMainWindow, QMenu, QPushButton, QVBoxLayout, QWidget

from .. import APP_NAME
from .lyrics_panel import LyricsPanel
from .menus import make_sleep_menu
from .playerbar import PlayerBar
from .titlebar import RADIUS, TitleBar
from .widgets import IconButton, glyph_icon, glyph_pixmap, motion

LYRICS_W = 400

ERROR_HTML = """<!doctype html><meta charset=utf-8><style>
body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;background:#0f0f0f;color:#e6e6e6;
font:15px/1.5 "%s",system-ui,sans-serif;text-align:center}
svg{width:48px;height:48px;fill:#8a8a8a}h1{font-size:20px;font-weight:600;margin:14px 0 6px}
p{color:#a8a8a8;margin:0 0 22px}a{display:inline-block;color:#0f0f0f;background:#e6e6e6;padding:9px 22px;
border-radius:99px;text-decoration:none;font-weight:600}a:hover{background:#fff}
a:focus-visible{outline:2px solid #fff;outline-offset:3px}
details{margin-top:26px;color:#8a8a8a;font-size:13px}summary{cursor:pointer}</style>
<body><div><svg viewBox="0 0 24 24"><path d="M19.35 10.04A7.49 7.49 0 0 0 12 4c-1.48 0-2.85.43-4.01 1.17l1.46 1.46a5.497 5.497
0 0 1 8.05 4.87v.5H19c1.66 0 3 1.34 3 3 0 1.13-.64 2.11-1.56 2.62l1.45 1.45C23.16 18.16 24 16.68 24 15c0-2.64-2.05-4.78-4.65-4.96zM3
5.27l2.75 2.74C2.56 8.15 0 10.77 0 14c0 3.31 2.69 6 6 6h11.73l2 2L21 20.73 4.27 4 3 5.27zM7.73 10l8 8H6c-2.21 0-4-1.79-4-4s1.79-4
4-4h1.73z"/></svg><h1>Can't reach YouTube Music</h1>
<p>Check your internet connection.<br>Cadence keeps trying and carries on when it's back.</p>
<a href="https://music.youtube.com/">Try now</a>
<details><summary>Details</summary>%s</details></div></body>"""


class Banner(QWidget):
    """One line under the title bar: what went wrong, the button that fixes it, and a way to dismiss it."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._fn = None
        self.icon = QLabel()
        self.icon.setFixedSize(18, 18)
        self.label = QLabel("")
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.button = QPushButton("")
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(self._act)
        self.close_btn = IconButton("close", "Dismiss", 14, pad=14)
        self.close_btn.clicked.connect(self.hide)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(16, 7, 10, 8)
        lay.setSpacing(10)
        lay.addWidget(self.icon)
        lay.addWidget(self.label, 1)
        lay.addWidget(self.button)
        lay.addWidget(self.close_btn)
        self.hide()

    def show_text(self, text, action="", fn=None):
        self.icon.setPixmap(glyph_pixmap("info", self.palette().text().color(), 18, self.devicePixelRatioF()))
        self.label.setText(text)
        self._fn = fn
        self.button.setText(action)
        self.button.setVisible(bool(action))
        self.setVisible(bool(text))

    def _act(self):
        self.hide()
        if self._fn:
            self._fn()

    def paintEvent(self, e):
        p = QPainter(self)
        text = self.palette().text().color()
        p.fillRect(self.rect(), self.palette().window().color())
        wash = QColor(text)
        wash.setAlpha(20)
        p.fillRect(self.rect(), wash)
        wash.setAlpha(26)
        p.fillRect(0, self.height() - 1, self.width(), 1, wash)


class LoadBar(QWidget):
    """Thin line across the top of the page while it loads, so a slow start doesn't look like a dead window."""

    def __init__(self, parent):
        super().__init__(parent)
        self._v = 0
        self._accent = QColor("#c9c9c9")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._hide = QTimer(self)
        self._hide.setSingleShot(True)
        self._hide.setInterval(250)
        self._hide.timeout.connect(self.hide)
        self.hide()

    def set_accent(self, c):
        self._accent = QColor(c)
        self.update()

    def set_progress(self, v):
        self._v = v
        if v >= 100:
            self._hide.start()
        else:
            self._hide.stop()
            self.show()
            self.raise_()
        self.update()

    def paintEvent(self, e):
        QPainter(self).fillRect(0, 0, int(self.width() * max(5, self._v) / 100), self.height(), self._accent)


class EdgeGrip(QWidget):
    """Invisible strip on a window edge: drag to resize through the compositor."""

    def __init__(self, win, edges, cursor):
        super().__init__(win)
        self.win = win
        self.edges = edges
        self.setCursor(cursor)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            h = self.win.windowHandle()
            if h:
                h.startSystemResize(self.edges)


class MainWindow(QMainWindow):
    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.s = app.settings
        self.csd = self.s["custom_titlebar"]
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app.icon)
        self.resize(1280, 820)
        self.setMinimumSize(760, 520)
        if self.csd:
            self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        self.view = QWebEngineView(self)
        self.view.setPage(app.page)
        self.view.setZoomFactor(self.s["zoom"])
        self.lyrics = LyricsPanel(app.player)
        self.lyrics.set_accent(app.accent)
        self._slide = None
        self.split = QWidget()
        hb = QHBoxLayout(self.split)
        hb.setContentsMargins(0, 0, 0, 0)
        hb.setSpacing(0)
        hb.addWidget(self.view, 1)
        hb.addWidget(self.lyrics, 0)
        self.lyrics.setFixedWidth(LYRICS_W)
        self.lyrics.setVisible(False)
        self.loadbar = LoadBar(self.split)

        self.bar = PlayerBar(app.player)
        self.banner = Banner()
        self._banner_timer = QTimer(self)
        self._banner_timer.setSingleShot(True)
        self._banner_timer.timeout.connect(lambda: self.show_banner(""))

        self._build_actions()
        self.titlebar = TitleBar(self)

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.titlebar)
        lay.addWidget(self.banner)
        lay.addWidget(self.split, 1)
        lay.addWidget(self.bar)
        self.setCentralWidget(central)

        self._build_shortcuts()
        self._wire()
        self._restore_geometry()
        self.bar.setVisible(self.s["native_bar"])
        self._full = False
        self._was_maximized = False
        self.grips = []
        if self.csd:
            self._build_grips()
        self._sync_state()
        # Without this the first button in the title bar would take the keyboard when the window opens.
        self.view.setFocus()

    def _build_actions(self):
        a = self.app
        self.a_back = QAction("Back", self)
        self.a_back.triggered.connect(lambda: a.web_history(-1))
        self.a_fwd = QAction("Forward", self)
        self.a_fwd.triggered.connect(lambda: a.web_history(1))
        self.a_reload = QAction("Reload  (F5)", self)
        self.a_reload.triggered.connect(a.reload)
        self.a_now = QAction("Show or hide now playing", self)
        self.a_now.setEnabled(False)
        self.a_now.triggered.connect(lambda: a.web_tab(None))
        self.a_search = QAction("Search  (Ctrl+L)", self)
        self.a_search.triggered.connect(a.focus_search)

    def build_menu(self):
        return self._build_menu()

    def _build_grips(self):
        C = Qt.CursorShape
        E = Qt.Edge
        spec = [
            (E.LeftEdge, C.SizeHorCursor), (E.RightEdge, C.SizeHorCursor),
            (E.TopEdge, C.SizeVerCursor), (E.BottomEdge, C.SizeVerCursor),
            (E.LeftEdge | E.TopEdge, C.SizeFDiagCursor), (E.RightEdge | E.BottomEdge, C.SizeFDiagCursor),
            (E.RightEdge | E.TopEdge, C.SizeBDiagCursor), (E.LeftEdge | E.BottomEdge, C.SizeBDiagCursor),
        ]
        self.grips = [EdgeGrip(self, edges, cur) for edges, cur in spec]
        self._place_grips()

    def _place_grips(self):
        if not self.grips:
            return
        w, h, t, c = self.width(), self.height(), 4, 12
        rects = [
            QRect(0, c, t, h - 2 * c), QRect(w - t, c, t, h - 2 * c),
            QRect(c, 0, w - 2 * c, t), QRect(c, h - t, w - 2 * c, t),
            QRect(0, 0, c, c), QRect(w - c, h - c, c, c),
            QRect(w - c, 0, c, c), QRect(0, h - c, c, c),
        ]
        edge = not (self.isMaximized() or self.isFullScreen())
        for g, r in zip(self.grips, rects):
            g.setGeometry(r)
            g.setVisible(edge)
            g.raise_()

    def toggle_maximized(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def _sync_state(self):
        flat = self.isMaximized() or self.isFullScreen() or not self.csd
        r = 0 if flat else RADIUS
        self.titlebar.set_radius(r)
        self.bar.set_radius(r if self.s["native_bar"] else 0)
        self.titlebar.set_maximized(self.isMaximized())
        self._place_grips()

    def changeEvent(self, e):
        if e.type() == QEvent.Type.WindowStateChange:
            if self._full and e.oldState() & Qt.WindowState.WindowFullScreen and not self.isFullScreen() \
                    and not self.isMinimized():
                QTimer.singleShot(0, lambda: self._set_fullscreen(False))
            self._sync_state()
        super().changeEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_grips()
        self.loadbar.setGeometry(0, 0, self.width(), 2)
        sliding = self._slide is not None and self._slide.state() == QVariantAnimation.State.Running
        if self.lyrics.isVisible() and not sliding:
            self.lyrics.setFixedWidth(self._lyrics_width())

    def _lyrics_width(self):
        """In a small window the page needs the room more than the lyrics do."""
        return max(300, min(LYRICS_W, int(self.width() * 0.38)))

    def _build_menu(self):
        a = self.app
        m = QMenu(self)
        m.addAction(glyph_icon("pip"), "Mini player\tCtrl+M", a.toggle_mini)
        m.addAction(glyph_icon("lyrics"), "Lyrics\tCtrl+Shift+L", lambda: self.bar.lyrics_btn.toggle())
        m.addMenu(make_sleep_menu(m, a.sleep))
        m.addSeparator()
        zoom = m.addMenu(glyph_icon("zoom"), "Zoom")
        zoom.addAction("Zoom in\tCtrl++", lambda: a.set_zoom(self.view.zoomFactor() + 0.1))
        zoom.addAction("Zoom out\tCtrl+-", lambda: a.set_zoom(self.view.zoomFactor() - 0.1))
        zoom.addSeparator()
        reset = zoom.addAction("", lambda: a.set_zoom(1.0))
        zoom.aboutToShow.connect(lambda: (
            reset.setText("Reset from %d %%\tCtrl+0" % round(self.view.zoomFactor() * 100)),
            reset.setEnabled(abs(self.view.zoomFactor() - 1.0) > 0.005)))
        m.addAction(glyph_icon("fullscreen"), "Full screen\tF11", self.toggle_fullscreen)
        m.addSeparator()
        m.addAction(glyph_icon("settings"), "Settings…\tCtrl+,", a.open_settings)
        m.addAction(glyph_icon("info"), "About Cadence", a.about)
        m.addSeparator()
        m.addAction(glyph_icon("quit"), "Quit\tCtrl+Q", a.quit)
        return m

    def _build_shortcuts(self):
        def sc(keys, fn):
            s = QShortcut(QKeySequence(keys), self)
            s.setContext(Qt.ShortcutContext.WindowShortcut)
            s.activated.connect(fn)
            return s
        a, p = self.app, self.app.player
        sc("Alt+Left", lambda: a.web_history(-1))
        sc("Alt+Right", lambda: a.web_history(1))
        sc("F5", a.reload)
        sc("Ctrl+R", a.reload)
        sc("Ctrl+L", a.focus_search)
        sc("Ctrl+M", a.toggle_mini)
        sc("Ctrl+,", a.open_settings)
        sc("Ctrl+Q", a.quit)
        sc("F11", self.toggle_fullscreen)
        sc("Ctrl+Shift+L", lambda: self.bar.lyrics_btn.toggle())
        sc("Ctrl+Right", p.next)
        sc("Ctrl+Left", p.prev)
        sc("Ctrl+Up", lambda: p.volume_step(self.s["volume_step"]))
        sc("Ctrl+Down", lambda: p.volume_step(-self.s["volume_step"]))
        sc("Ctrl++", lambda: a.set_zoom(self.view.zoomFactor() + 0.1))
        sc("Ctrl+=", lambda: a.set_zoom(self.view.zoomFactor() + 0.1))
        sc("Ctrl+-", lambda: a.set_zoom(self.view.zoomFactor() - 0.1))
        sc("Ctrl+0", lambda: a.set_zoom(1.0))
        sc("Ctrl+B", lambda: a.web_nav(0))
        # Only while full screen: otherwise it would swallow the Escape that closes the page's own menus.
        self._esc = sc("Escape", lambda: self._set_fullscreen(False))
        self._esc.setEnabled(False)

    def _wire(self):
        a = self.app
        pg = a.page
        self.bar.openNowPlaying.connect(lambda: a.web_tab(None))
        self.bar.queueRequested.connect(lambda: a.web_tab(0))
        self.bar.miniRequested.connect(a.toggle_mini)
        self.bar.lyricsToggled.connect(self.set_lyrics_visible)
        self.bar.sleepRequested.connect(self._sleep_popup)
        pg.urlChanged.connect(lambda *_: self._nav_state())
        a.sleep.changed.connect(lambda: self.bar.set_sleep(a.sleep.active, a.sleep.describe()))
        pg.loadFinished.connect(lambda *_: self._nav_state())
        pg.fullScreenRequested.connect(self._fullscreen_request)
        pg.loadingChanged.connect(self._loading_changed)
        pg.loadProgress.connect(self.loadbar.set_progress)
        pg.loadFinished.connect(lambda *_: self.loadbar.set_progress(100))
        a.player.changed.connect(self._title)
        a.settings.changed.connect(self._setting_changed)

    def _sleep_popup(self):
        m = make_sleep_menu(self, self.app.sleep)
        b = self.bar.sleep_btn
        m.exec(b.mapToGlobal(b.rect().topLeft()) - QPoint(0, m.sizeHint().height()))

    def _nav_state(self):
        h = self.app.page.history()
        self.a_back.setEnabled(h.canGoBack())
        self.a_fwd.setEnabled(h.canGoForward())
        u = self.app.page.url()
        first = u.path().strip("/").split("/")[0] if u.host() == "music.youtube.com" else None
        self.titlebar.set_page({"": 0, "explore": 1, "library": 2}.get(first, -1))

    def _loading_changed(self, info):
        from PyQt6.QtWebEngineCore import QWebEngineLoadingInfo as L
        if info.status() == L.LoadStatus.LoadFailedStatus and info.errorDomain() in (
                L.ErrorDomain.ConnectionErrorDomain, L.ErrorDomain.DnsErrorDomain, L.ErrorDomain.CertificateErrorDomain,
                L.ErrorDomain.InternalErrorDomain) and info.errorCode() != -3:  # -3: replaced by a newer load
            self.app.page.setHtml(ERROR_HTML % (
                html.escape(self.font().family(), quote=True), html.escape(info.errorString() or "No details")),
                QUrl("about:blank"))
            self.app.load_failed(info.url())

    def _title(self):
        p = self.app.player
        self.a_now.setEnabled(p.available)
        if p.available:
            t = "%s — %s" % (p.display_title, p.artist) if p.artist else p.display_title
            self.setWindowTitle(("▶ " if p.playing else "") + t)
            self.titlebar.set_title(t)
        else:
            self.setWindowTitle(APP_NAME)
            self.titlebar.set_title("")

    def _setting_changed(self, key):
        if key == "native_bar":
            self.bar.setVisible(self.s["native_bar"] and not self._full)
            self._sync_state()

    def _slide_lyrics(self, show):
        want = self._lyrics_width()
        cur = self.lyrics.width() if self.lyrics.isVisible() else 0
        if self._slide is not None:
            self._slide.stop()
        if show:
            self.lyrics.setFixedWidth(max(1, cur))
            self.lyrics.setVisible(True)
        if not motion(260):
            self.lyrics.setFixedWidth(want)
            self.lyrics.setVisible(show)
            return
        a = QVariantAnimation(self)
        a.setDuration(motion(260))
        a.setEasingCurve(QEasingCurve.Type.OutCubic)
        a.setStartValue(float(cur))
        a.setEndValue(float(want if show else 0))
        a.valueChanged.connect(lambda v: self.lyrics.setFixedWidth(max(1, int(v))))
        if not show:
            a.finished.connect(lambda: self.lyrics.setVisible(False))
        self._slide = a
        a.start()

    def set_lyrics_visible(self, on):
        if self.isVisible():
            self._slide_lyrics(on)
        else:
            self.lyrics.setFixedWidth(self._lyrics_width())
            self.lyrics.setVisible(on)
        if self.bar.lyrics_btn.isChecked() != on:
            self.bar.lyrics_btn.setChecked(on)
        self.s["lyrics_panel"] = on
        if on:
            self.app.fetch_lyrics()

    def show_banner(self, text, ms=0, action="", fn=None):
        self._banner_timer.stop()
        self.banner.show_text(text, action, fn)
        if text and ms:
            self._banner_timer.start(ms)

    def _fullscreen_request(self, req):
        req.accept()
        self._set_fullscreen(req.toggleOn())

    def toggle_fullscreen(self):
        self._set_fullscreen(not self._full)

    def _set_fullscreen(self, on):
        if on == self._full:
            return
        self._full = on
        self._esc.setEnabled(on)
        self.titlebar.setVisible(not on)
        self.bar.setVisible(not on and self.s["native_bar"])
        if on:
            self._was_maximized = self.isMaximized()
            self.showFullScreen()
        else:
            if self._was_maximized:
                self.showMaximized()
            else:
                self.showNormal()
            self.app.page.runJavaScript("document.fullscreenElement&&document.exitFullscreen()")

    def _restore_geometry(self):
        g = self.s["geometry"]
        if g:
            self.restoreGeometry(QByteArray.fromBase64(g.encode()))

    def closeEvent(self, e):
        if not self._full:
            self.s["geometry"] = bytes(self.saveGeometry().toBase64()).decode()
        if self.app.quitting:
            e.accept()
            return
        if self.s["close_to_tray"] and self.app.can_hide():
            e.ignore()
            self.hide()
        else:
            e.ignore()
            self.app.quit()
