import html
import os
from functools import lru_cache
from pathlib import Path

from PyQt6.QtCore import QByteArray, QEvent, QObject, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtGui import (
    QColor, QFont, QFontMetrics, QGuiApplication, QIcon, QImage, QPainter, QPainterPath, QPen, QPixmap,
)
from PyQt6.QtWidgets import QAbstractButton, QLabel, QSizePolicy, QToolButton, QToolTip, QWidget

DEFAULT_ACCENT = QColor("#c9c9c9")


@lru_cache(maxsize=1)
def _motion_factor() -> float:
    """Plasma's animation speed setting; 0 means the user turned animations off."""
    f = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "kdeglobals"
    section = ""
    try:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("["):
                section = line.strip()
            elif section == "[KDE]" and line.startswith("AnimationDurationFactor="):
                return max(0.0, min(3.0, float(line.split("=", 1)[1])))
    except (OSError, ValueError):
        pass
    return 1.0


def motion(ms: int) -> int:
    return int(ms * _motion_factor())


def ink(accent: QColor, w: QWidget) -> QColor:
    """The album colour is picked for dark surfaces; on a light theme it needs to be darker to be seen."""
    if w.palette().window().color().lightnessF() < 0.5:
        return QColor(accent)
    h, s, v, _ = accent.getHsvF()
    return QColor.fromHsvF(max(0.0, h), min(1.0, s * 1.15), min(v, 0.55))


def steady_digits(w: QWidget):
    """Same-width digits, so a running clock doesn't wobble. Needs Qt 6.7 and a font that has them."""
    f = w.font()
    try:
        f.setFeature(QFont.Tag("tnum"), 1)
    except (AttributeError, TypeError):
        return
    w.setFont(f)


class _PaletteWatch(QWidget):
    """Never shown. A label with its own colour isn't told when the desktop theme changes; a plain widget is."""

    switched = pyqtSignal()

    def changeEvent(self, e):
        if e.type() in (QEvent.Type.ApplicationPaletteChange, QEvent.Type.PaletteChange):
            self.switched.emit()
        super().changeEvent(e)


_watch = None


class _Muted(QObject):
    """Greyed text that follows the desktop theme when it switches between dark and light while Cadence runs."""

    def __init__(self, w):
        super().__init__(w)
        self._w = w
        _watch.switched.connect(self.apply)
        self.apply()

    def apply(self):
        c = QGuiApplication.palette().text().color()
        css = "color: rgba(%d, %d, %d, 160);" % (c.red(), c.green(), c.blue())
        if css != self._w.styleSheet():
            self._w.setStyleSheet(css)


def mute(w: QWidget):
    global _watch
    if _watch is None:
        _watch = _PaletteWatch()
    w._muted = _Muted(w)


def rounded_bg(p: QPainter, w: QWidget, alpha: float, radius=8.0, inset=1.0):
    c = QColor(w.palette().text().color())
    c.setAlphaF(alpha)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(c)
    p.drawRoundedRect(QRectF(w.rect()).adjusted(inset, inset, -inset, -inset), radius, radius)


def focus_ring(p: QPainter, w: QWidget, radius=8.0):
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(w.palette().text().color(), 1.5))
    p.drawRoundedRect(QRectF(w.rect()).adjusted(1.5, 1.5, -1.5, -1.5), radius, radius)


class KeyFocus:
    """Reachable with Tab, but the ring only shows for people who got there with the keyboard."""

    _ring = False

    def focusInEvent(self, e):
        self._ring = e.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason)
        super().focusInEvent(e)
        self.update()

    def focusOutEvent(self, e):
        self._ring = False
        super().focusOutEvent(e)
        self.update()


def fmt_time(sec: float) -> str:
    sec = max(0, int(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


GLYPHS = {
    "heart": "M16.5 3c-1.74 0-3.41.81-4.5 2.09C10.91 3.81 9.24 3 7.5 3 4.42 3 2 5.42 2 8.5c0 3.78 3.4 6.86 8.55 11.54L12 21.35l1.45-1.32C18.6 15.36 22 12.28 22 8.5 22 5.42 19.58 3 16.5 3zm-4.4 15.55l-.1.1-.1-.1C7.14 14.24 4 11.39 4 8.5 4 6.5 5.5 5 7.5 5c1.54 0 3.04.99 3.57 2.36h1.87C13.46 5.99 14.96 5 16.5 5c2 0 3.5 1.5 3.5 3.5 0 2.89-3.14 5.74-7.9 10.05z",
    "heart-fill": "M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z",
    "thumb-down": "M15 3H6c-.83 0-1.54.5-1.84 1.22l-3.02 7.05c-.09.23-.14.47-.14.73v2c0 1.1.9 2 2 2h6.31l-.95 4.57-.03.32c0 .41.17.79.44 1.06L9.83 23l6.59-6.59c.36-.36.58-.86.58-1.41V5c0-1.1-.9-2-2-2zm0 12l-4.34 4.34L12 14H3v-2l3-7h9v10zm4-12h4v12h-4z",
    "thumb-down-fill": "M15 3H6c-.83 0-1.54.5-1.84 1.22l-3.02 7.05c-.09.23-.14.47-.14.73v2c0 1.1.9 2 2 2h6.31l-.95 4.57-.03.32c0 .41.17.79.44 1.06L9.83 23l6.59-6.59c.36-.36.58-.86.58-1.41V5c0-1.1-.9-2-2-2zm4 0v12h4V3h-4z",
    "expand": "M21 11V3h-8l3.29 3.29-10 10L3 13v8h8l-3.29-3.29 10-10z",
    "close": "M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z",
    "search": "M15.5 14h-.79l-.28-.27A6.47 6.47 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z",
    "play": "M8 5v14l11-7z",
    "pause": "M6 19h4V5H6v14zm8-14v14h4V5h-4z",
    "next": "M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z",
    "prev": "M6 6h2v12H6zm3.5 6l8.5 6V6z",
    "shuffle": "M10.59 9.17L5.41 4 4 5.41l5.17 5.17 1.42-1.41zM14.5 4l2.04 2.04L4 18.59 5.41 20 17.96 7.46 20 9.5V4h-5.5zm.33 9.41l-1.41 1.41 3.13 3.13L14.5 20H20v-5.5l-2.04 2.04-3.13-3.13z",
    "repeat": "M7 7h10v3l4-4-4-4v3H5v6h2V7zm10 10H7v-3l-4 4 4 4v-3h12v-6h-2v4z",
    "repeat-one": "M7 7h10v3l4-4-4-4v3H5v6h2V7zm10 10H7v-3l-4 4 4 4v-3h12v-6h-2v4zm-4-2V9h-1l-2 1v1h1.5v4H13z",
    "volume": "M3 9v6h4l5 5V4L7 9H3zm13.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM14 3.23v2.06c2.89.86 5 3.54 5 6.71s-2.11 5.85-5 6.71v2.06c4.01-.91 7-4.49 7-8.77s-2.99-7.86-7-8.77z",
    "volume-low": "M18.5 12c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM5 9v6h4l5 5V4L9 9H5z",
    "volume-off": "M16.5 12c0-1.77-1.02-3.29-2.5-4.03v2.21l2.45 2.45c.03-.2.05-.41.05-.63zm2.5 0c0 .94-.2 1.82-.54 2.64l1.51 1.51C20.63 14.91 21 13.5 21 12c0-4.28-2.99-7.86-7-8.77v2.06c2.89.86 5 3.54 5 6.71zM4.27 3L3 4.27 7.73 9H3v6h4l5 5v-6.73l4.25 4.25c-.67.52-1.42.93-2.25 1.18v2.06c1.38-.31 2.63-.95 3.69-1.81L19.73 21 21 19.73l-9-9L4.27 3zM12 4L9.91 6.09 12 8.18V4z",
    "back": "M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z",
    "forward": "M12 4l-1.41 1.41L16.17 11H4v2h12.17l-5.58 5.59L12 20l8-8z",
    "reload": "M17.65 6.35C16.2 4.9 14.21 4 12 4c-4.42 0-7.99 3.58-7.99 8s3.57 8 7.99 8c3.73 0 6.84-2.55 7.73-6h-2.08c-.82 2.33-3.04 4-5.65 4-3.31 0-6-2.69-6-6s2.69-6 6-6c1.66 0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z",
    "home": "M10 20v-6h4v6h5v-8h3L12 3 2 12h3v8z",
    "menu": "M3 18h18v-2H3v2zm0-5h18v-2H3v2zm0-7v2h18V6H3z",
    "lyrics": "M3 18h12v-2H3v2zM3 6v2h18V6H3zm0 7h18v-2H3v2z",
    "queue": "M15 6H3v2h12V6zm0 4H3v2h12v-2zM3 16h8v-2H3v2zM17 6v8.18c-.31-.11-.65-.18-1-.18-1.66 0-3 1.34-3 3s1.34 3 3 3 3-1.34 3-3V8h3V6h-5z",
    "note": "M12 3v10.55c-.59-.34-1.27-.55-2-.55-2.21 0-4 1.79-4 4s1.79 4 4 4 4-1.79 4-4V7h4V3h-6z",
    "timer": "M15 1H9v2h6V1zm-4 13h2V8h-2v6zm8.03-6.61l1.42-1.42c-.43-.51-.9-.99-1.41-1.41l-1.42 1.42C16.07 4.74 14.12 4 12 4c-4.97 0-9 4.03-9 9s4.02 9 9 9 9-4.03 9-9c0-2.12-.74-4.07-1.97-5.61zM12 20c-3.87 0-7-3.13-7-7s3.13-7 7-7 7 3.13 7 7-3.13 7-7 7z",
    "settings": "M19.14 12.94c.04-.3.06-.61.06-.94 0-.32-.02-.64-.07-.94l2.03-1.58c.18-.14.23-.41.12-.61l-1.92-3.32c-.12-.22-.37-.29-.59-.22l-2.39.96c-.5-.38-1.03-.7-1.62-.94l-.36-2.54c-.04-.24-.24-.41-.48-.41h-3.84c-.24 0-.43.17-.47.41l-.36 2.54c-.59.24-1.13.57-1.62.94l-2.39-.96c-.22-.08-.47 0-.59.22L2.74 8.87c-.12.21-.08.47.12.61l2.03 1.58c-.05.3-.09.63-.09.94s.02.64.07.94l-2.03 1.58c-.18.14-.23.41-.12.61l1.92 3.32c.12.22.37.29.59.22l2.39-.96c.5.38 1.03.7 1.62.94l.36 2.54c.05.24.24.41.48.41h3.84c.24 0 .44-.17.47-.41l.36-2.54c.59-.24 1.13-.56 1.62-.94l2.39.96c.22.08.47 0 .59-.22l1.92-3.32c.12-.22.07-.47-.12-.61l-2.01-1.58zM12 15.6c-1.98 0-3.6-1.62-3.6-3.6s1.62-3.6 3.6-3.6 3.6 1.62 3.6 3.6-1.62 3.6-3.6 3.6z",
    "info": "M11 7h2v2h-2zm0 4h2v6h-2zm1-9C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 18c-4.41 0-8-3.59-8-8s3.59-8 8-8 8 3.59 8 8-3.59 8-8 8z",
    "fullscreen": "M7 14H5v5h5v-2H7v-3zm-2-4h2V7h3V5H5v5zm12 7h-3v2h5v-5h-2v3zM14 5v2h3v3h2V5h-5z",
    "quit": "M17 7l-1.41 1.41L18.17 11H8v2h10.17l-2.58 2.58L17 17l5-5zM4 5h8V3H4c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h8v-2H4V5z",
    "zoom": "M15.5 14h-.79l-.28-.27C15.41 12.59 16 11.11 16 9.5 16 5.91 13.09 3 9.5 3S3 5.91 3 9.5 5.91 16 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14zm2.5-4h-2v2H9v-2H7V9h2V7h1v2h2v1z",
    "pip": "M19 7h-8v6h8V7zm2-4H3c-1.1 0-2 .9-2 2v14c0 1.1.9 1.98 2 1.98h18c1.1 0 2-.88 2-1.98V5c0-1.1-.9-2-2-2zm0 16.01H3V4.98h18v14.03z",
}

# Drawn when the desktop has no icon theme, so no button is ever blank.
BUILT_IN = {
    "media-playback-start": "play", "media-playback-pause": "pause",
    "media-skip-forward": "next", "media-skip-backward": "prev",
    "media-playlist-shuffle": "shuffle", "media-playlist-repeat": "repeat", "media-playlist-repeat-song": "repeat-one",
    "audio-volume-high": "volume", "audio-volume-medium": "volume-low", "audio-volume-low": "volume-low",
    "audio-volume-muted": "volume-off", "go-previous": "back", "go-next": "forward", "view-refresh": "reload",
    "go-home": "home", "application-menu": "menu", "view-media-lyrics": "lyrics", "view-media-playlist": "queue",
    "view-media-track": "note", "media-optical": "note", "chronometer": "timer", "window-pip-enter": "pip",
    "configure": "settings", "application-exit": "quit", "window": "expand",
}


def glyph_pixmap(name: str, color: QColor, size: int, dpr: float = 1.0) -> QPixmap:
    svg = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="%s" d="%s"/></svg>' % (
        color.name(), GLYPHS[name])
    px = max(1, round(size * dpr))
    pm = QPixmap(px, px)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p)
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


def glyph_icon(name: str, color: QColor | None = None, size: int = 16) -> QIcon:
    color = color or QGuiApplication.palette().text().color()
    ic = QIcon()
    for s in (size, size * 2):
        ic.addPixmap(glyph_pixmap(name, color, s))
    return ic


def themed(name: str, fallback: str = "") -> QIcon:
    ic = QIcon.fromTheme(name)
    if ic.isNull() and fallback:
        ic = QIcon.fromTheme(fallback)
    if ic.isNull() and name in BUILT_IN:
        ic = glyph_icon(BUILT_IN[name])
    return ic


class IconButton(KeyFocus, QToolButton):
    """Flat button from Cadence's own icon set, so every control has the same weight whatever the icon theme."""

    def __init__(self, glyph, tip="", size=20, checkable=False, pad=12, parent=None):
        super().__init__(parent)
        self._glyph = glyph
        self._size = size
        self._tint = None
        self._accent = QColor(DEFAULT_ACCENT)
        self._cache = {}
        self.setCheckable(checkable)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setFixedSize(size + pad, size + pad)
        self.set_tip(tip)

    def set_tip(self, tip, keys=""):
        self.setToolTip("%s  (%s)" % (tip, keys) if keys else tip)
        self.setAccessibleName(tip)

    def set_glyph(self, name, tint=None):
        if name != self._glyph or tint != self._tint:
            self._glyph, self._tint = name, tint
            self.update()

    def set_accent(self, c):
        self._accent = QColor(c)
        self.update()

    def _pixmap(self, color):
        dpr = self.devicePixelRatioF()
        key = (self._glyph, color.rgba(), dpr)
        if key not in self._cache:
            if len(self._cache) > 8:
                self._cache.clear()
            self._cache[key] = glyph_pixmap(self._glyph, color, self._size, dpr)
        return self._cache[key]

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        if self.isEnabled() and (self.isDown() or self.underMouse()):
            rounded_bg(p, self, 0.18 if self.isDown() else 0.09)
        col = self.palette().text().color()
        if on:
            col = ink(self._accent, self)
        elif self._tint is not None:
            col = ink(self._tint, self)
        p.setOpacity(0.28 if not self.isEnabled() else 1.0 if on or self._tint or self.underMouse() else 0.8)
        x = (self.width() - self._size) / 2
        p.drawPixmap(QPointF(x, x), self._pixmap(col))
        if on:
            # The dot says "on" for anyone who can't tell the colours apart.
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(col)
            p.drawEllipse(QPointF(self.width() / 2, self.height() - 3.0), 1.8, 1.8)
        p.setOpacity(1.0)
        if self._ring:
            focus_ring(p, self)


class RoundButton(KeyFocus, QAbstractButton):
    """Filled circular play/pause button."""

    def __init__(self, size=44, parent=None):
        super().__init__(parent)
        self._playing = False
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._describe()

    def _describe(self):
        name = "Pause" if self._playing else "Play"
        self.setToolTip(name)
        self.setAccessibleName(name)

    def set_playing(self, playing: bool):
        if playing != self._playing:
            self._playing = playing
            self._describe()
            self.update()

    def enterEvent(self, e):
        super().enterEvent(e)
        self.update()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        col = QColor(self.palette().text().color())
        d = self.width()
        inset = 2.0
        if not self.isEnabled():
            col.setAlphaF(0.22)
        elif self.isDown():
            col.setAlphaF(0.8)
            inset = 3.0
        elif self.underMouse():
            inset = 1.0
        else:
            col.setAlphaF(0.92)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawEllipse(QRectF(inset, inset, d - 2 * inset, d - 2 * inset))
        fg = self.palette().window().color()
        p.setBrush(fg)
        c = d / 2
        k = d * 0.2
        if self._playing:
            bw, bh = d * 0.1, d * 0.34
            p.drawRoundedRect(QRectF(c - bw * 1.6, c - bh / 2, bw, bh), 1.5, 1.5)
            p.drawRoundedRect(QRectF(c + bw * 0.6, c - bh / 2, bw, bh), 1.5, 1.5)
        else:
            path = QPainterPath()
            path.moveTo(c - k * 0.55, c - k * 0.95)
            path.lineTo(c - k * 0.55, c + k * 0.95)
            path.lineTo(c + k * 1.05, c)
            path.closeSubpath()
            p.setPen(QPen(fg, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.drawPath(path)
        if self._ring:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(fg, 1.5))
            p.drawEllipse(QRectF(4, 4, d - 8, d - 8))


class ElidedLabel(QLabel):
    clicked = pyqtSignal()

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self._full = text
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(20)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.NoTextInteraction)

    def setText(self, text):
        if text != self._full:
            self._full = text
            self._elide()

    def text(self):
        return self._full

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()

    def refit(self):
        self._elide()

    def _elide(self):
        fm = QFontMetrics(self.font())
        shown = fm.elidedText(self._full, Qt.TextElideMode.ElideRight, max(0, self.contentsRect().width()))
        super().setText(shown)
        self.setToolTip("<span>%s</span>" % html.escape(self._full) if shown != self._full else "")

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(e)


class ArtLabel(QWidget):
    clicked = pyqtSignal()

    def __init__(self, size=56, radius=8, tip="Show or hide now playing", parent=None):
        super().__init__(parent)
        self._img = None
        self._pm = None
        self._radius = radius
        self._tip = tip
        self.setFixedSize(size, size)
        self.set_active(False)

    def set_active(self, on):
        """Nothing to open while nothing plays, so don't look clickable either."""
        self.setEnabled(on)
        self.setToolTip(self._tip if on else "")
        self.setCursor(Qt.CursorShape.PointingHandCursor if on else Qt.CursorShape.ArrowCursor)

    def set_image(self, img: QImage | None):
        self._img = None if img is None or img.isNull() else img
        self._pm = None
        self.update()

    def _scaled(self):
        dpr = self.devicePixelRatioF()
        if self._pm is None or self._pm.devicePixelRatio() != dpr:
            px = round(self.width() * dpr)
            s = self._img.scaled(px, px, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                 Qt.TransformationMode.SmoothTransformation)
            self._pm = QPixmap.fromImage(s.copy((s.width() - px) // 2, (s.height() - px) // 2, px, px))
            self._pm.setDevicePixelRatio(dpr)
        return self._pm

    def enterEvent(self, e):
        super().enterEvent(e)
        self.update()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), self._radius, self._radius)
        p.setClipPath(path)
        if self._img is not None:
            p.drawPixmap(0, 0, self._scaled())
        else:
            c = QColor(self.palette().text().color())
            c.setAlphaF(0.07)
            p.fillRect(self.rect(), c)
            self._glyph(p, "note", self.palette().text().color(), 0.35, 0.42)
        if self.isEnabled() and self.underMouse():
            p.fillRect(self.rect(), QColor(0, 0, 0, 120))
            self._glyph(p, "expand", QColor("#ffffff"), 0.95, 0.36)
        else:
            # A hairline keeps very dark covers from melting into the bar.
            edge = QColor(self.palette().text().color())
            edge.setAlphaF(0.10)
            p.setPen(QPen(edge, 1))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self._radius, self._radius)

    def _glyph(self, p, name, color, opacity, frac):
        s = round(self.width() * frac)
        p.setOpacity(opacity)
        p.drawPixmap(QPointF((self.width() - s) / 2, (self.height() - s) / 2),
                     glyph_pixmap(name, color, s, self.devicePixelRatioF()))
        p.setOpacity(1.0)


class SeekBar(KeyFocus, QWidget):
    """Thin custom slider: click or drag anywhere to jump. `label` turns a position into the hover hint."""

    moved = pyqtSignal(float)
    released = pyqtSignal(float)
    wheeled = pyqtSignal(int)
    stepped = pyqtSignal(int)

    def __init__(self, name="", label=None, parent=None):
        super().__init__(parent)
        self._label = label
        self.setAccessibleName(name)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._v = 0.0
        self._hover = False
        self._drag = False
        self._accent = DEFAULT_ACCENT
        self._wheel = False
        self._wheel_acc = 0
        self.setMinimumHeight(18)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def sizeHint(self):
        return QSize(120, 18)

    def set_accent(self, c: QColor):
        self._accent = c
        self.update()

    def set_value(self, v: float):
        if self._drag:
            return
        v = max(0.0, min(1.0, v))
        if abs(v - self._v) > 1e-4:
            self._v = v
            self.update()

    def value(self):
        return self._v

    @property
    def dragging(self):
        return self._drag

    def cancel_drag(self):
        """Forget a drag that can no longer end normally: the track changed or the bar was disabled."""
        if self._drag:
            self._drag = False
            self.update()

    def changeEvent(self, e):
        if e.type() == QEvent.Type.EnabledChange and not self.isEnabled():
            self.cancel_drag()
        super().changeEvent(e)

    def hideEvent(self, e):
        self.cancel_drag()
        super().hideEvent(e)

    def _pos_to_value(self, x):
        pad = 6
        w = max(1, self.width() - 2 * pad)
        return max(0.0, min(1.0, (x - pad) / w))

    def enterEvent(self, e):
        self._hover = True
        self._hint(e.position().x())
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        if self._label:
            QToolTip.hideText()
        self.update()

    def _hint(self, x):
        """Says where a click would land, above the pointer."""
        if self._label and self.isEnabled():
            x = max(0, min(self.width(), int(x)))
            QToolTip.showText(self.mapToGlobal(QPointF(x - 8, -46)).toPoint(), self._label(self._pos_to_value(x)), self)

    def keyPressEvent(self, e):
        step = {Qt.Key.Key_Right: 1, Qt.Key.Key_Up: 1, Qt.Key.Key_Left: -1, Qt.Key.Key_Down: -1}.get(e.key())
        if step and not e.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            self.stepped.emit(step)
        else:
            super().keyPressEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._drag = True
            self._v = self._pos_to_value(e.position().x())
            self.moved.emit(self._v)
            self.update()

    def mouseMoveEvent(self, e):
        self._hint(e.position().x())
        if self._drag:
            self._v = self._pos_to_value(e.position().x())
            self.moved.emit(self._v)
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag and e.button() == Qt.MouseButton.LeftButton:
            self._drag = False
            self.released.emit(self._v)
            self.update()

    def enable_wheel(self):
        self._wheel = True

    def wheelEvent(self, e):
        d = e.angleDelta().y()
        if self._wheel and d:
            # Touchpads send many tiny steps; one notch of a mouse wheel is 120.
            if d * self._wheel_acc < 0:
                self._wheel_acc = 0
            self._wheel_acc += d
            n = int(self._wheel_acc / 120)
            if n:
                self._wheel_acc -= n * 120
                self.wheeled.emit(n)
            e.accept()
        else:
            e.ignore()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pad = 6
        w = self.width() - 2 * pad
        big = (self._hover or self._drag) and self.isEnabled()
        h = 6 if big else 4
        y = (self.height() - h) / 2
        groove = QColor(self.palette().text().color())
        groove.setAlphaF(0.18)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(groove)
        p.drawRoundedRect(QRectF(pad, y, w, h), h / 2, h / 2)
        p.setBrush(ink(self._accent, self) if self.isEnabled() else groove)
        fw = w * self._v
        p.drawRoundedRect(QRectF(pad, y, max(h, fw) if self._v > 0 else 0, h), h / 2, h / 2)
        if (big or self._ring) and self.isEnabled():
            p.setBrush(self.palette().text().color())
            p.drawEllipse(QPointF(pad + fw, self.height() / 2), 6, 6)
        if self._ring:
            focus_ring(p, self, 7)
