from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QAbstractButton, QHBoxLayout, QToolButton, QWidget

from .widgets import ElidedLabel, IconButton, KeyFocus, focus_ring, mute, rounded_bg

HEIGHT = 42
RADIUS = 12


class PageTab(KeyFocus, QAbstractButton):
    """Home / Explore / Library. The page you're on is filled in."""

    def __init__(self, text, parent=None):
        super().__init__(parent)
        self.setText(text)
        self.setAccessibleName(text)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._current = False
        self.setFixedSize(self.fontMetrics().horizontalAdvance(text) + 24, 28)

    def set_current(self, on):
        if on != self._current:
            self._current = on
            self.setAccessibleDescription("Current page" if on else "")
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        hot = self.underMouse()
        if self._current or hot or self.isDown():
            rounded_bg(p, self, 0.18 if self.isDown() else 0.13 if self._current else 0.07)
        c = QColor(self.palette().text().color())
        c.setAlphaF(1.0 if self._current or hot else 0.72)
        p.setPen(c)
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())
        if self._ring:
            focus_ring(p, self)


class WindowButton(QAbstractButton):
    """Minimal minimise / maximise / restore / close glyph button."""

    def __init__(self, kind, tip, parent=None):
        super().__init__(parent)
        self.kind = kind
        self._hover = False
        self.setToolTip(tip)
        self.setAccessibleName(tip)
        self.setFixedSize(34, 28)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def set_kind(self, kind):
        self.kind = kind
        self.update()

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        text = self.palette().text().color()
        danger = self.kind == "close"
        if self._hover or self.isDown():
            bg = QColor("#e5484d") if danger else QColor(text)
            if not danger:
                bg.setAlphaF(0.20 if self.isDown() else 0.11)
            elif self.isDown():
                bg = bg.darker(120)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bg)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 7, 7)
        fg = QColor("#ffffff") if (danger and (self._hover or self.isDown())) else QColor(text)
        fg.setAlphaF(1.0 if self._hover else 0.72)
        pen = QPen(fg, 1.3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        c = QPointF(self.width() / 2, self.height() / 2)
        k = 4.5
        if self.kind == "min":
            p.drawLine(QPointF(c.x() - k, c.y() + 0.5), QPointF(c.x() + k, c.y() + 0.5))
        elif self.kind == "max":
            p.drawRoundedRect(QRectF(c.x() - k, c.y() - k, 2 * k, 2 * k), 1.8, 1.8)
        elif self.kind == "restore":
            p.drawRoundedRect(QRectF(c.x() - k, c.y() - k + 2, 2 * k - 2, 2 * k - 2), 1.6, 1.6)
            path = QPainterPath()
            path.moveTo(c.x() - k + 2.5, c.y() - k + 2)
            path.lineTo(c.x() - k + 2.5, c.y() - k)
            path.lineTo(c.x() + k, c.y() - k)
            path.lineTo(c.x() + k, c.y() + k - 2.5)
            path.lineTo(c.x() + k - 2, c.y() + k - 2.5)
            p.drawPath(path)
        else:
            p.drawLine(QPointF(c.x() - k + 0.5, c.y() - k + 0.5), QPointF(c.x() + k - 0.5, c.y() + k - 0.5))
            p.drawLine(QPointF(c.x() + k - 0.5, c.y() - k + 0.5), QPointF(c.x() - k + 0.5, c.y() + k - 0.5))


class TitleBar(QWidget):
    """One slim row: navigation, page tabs, now-playing, tools and (optionally) window controls."""

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        self.csd = win.csd
        self._radius = RADIUS if self.csd else 0
        self.setFixedHeight(HEIGHT)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 8, 0)
        lay.setSpacing(2)

        self._right = []
        tools = []
        for act, glyph in ((win.a_back, "back"), (win.a_fwd, "forward"), (win.a_reload, "reload")):
            tools.append(self._tool(act, glyph))
        self.tabs = []
        for i, name in enumerate(("Home", "Explore", "Library")):
            b = PageTab(name)
            b.clicked.connect(lambda _=False, i=i: win.app.web_nav(i))
            self.tabs.append(b)
        for b in tools:
            lay.addWidget(b)
        lay.addSpacing(10)
        for b in self.tabs:
            lay.addWidget(b)

        self.title = ElidedLabel("")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mute(self.title)
        self.title.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(self.title, 1)

        self.menu_btn = IconButton("menu", "Menu", 18)
        self.menu_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu_btn.setMenu(win.build_menu())
        self._right += [self._tool(win.a_now, "note"), self._tool(win.a_search, "search"), self.menu_btn]
        for b in self._right:
            lay.addWidget(b)

        self.b_min = self.b_max = self.b_close = None
        if self.csd:
            lay.addSpacing(10)
            self.b_min = WindowButton("min", "Minimise")
            self.b_max = WindowButton("max", "Maximise")
            self.b_close = WindowButton("close", "Close")
            self.b_min.clicked.connect(win.showMinimized)
            self.b_max.clicked.connect(win.toggle_maximized)
            self.b_close.clicked.connect(win.close)
            for b in (self.b_min, self.b_max, self.b_close):
                lay.addWidget(b)
                self._right.append(b)

    def _tool(self, action, glyph):
        b = IconButton(glyph, action.toolTip(), 18)
        b.clicked.connect(action.trigger)
        b.setEnabled(action.isEnabled())
        action.enabledChanged.connect(b.setEnabled)
        return b

    def set_title(self, text):
        self.title.setText(text)
        self._centre_title()

    def set_page(self, index):
        for i, b in enumerate(self.tabs):
            b.set_current(i == index)

    def _centre_title(self):
        """Centre on the window rather than on the gap between the buttons, whenever the text fits that way."""
        left = self.tabs[-1].geometry().right() + 1
        right = self.width() - self._right[0].geometry().left()
        lean = left - right
        free = self.title.width() - abs(lean) - 24
        fits = self.title.fontMetrics().horizontalAdvance(self.title.text()) <= free
        m = (12, 0, 12 + lean, 0) if lean > 0 else (12 - lean, 0, 12, 0)
        self.title.setContentsMargins(*(m if fits else (12, 0, 12, 0)))
        self.title.refit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.layout().activate()
        self._centre_title()

    def set_radius(self, r):
        self._radius = r if self.csd else 0
        self.update()

    def set_maximized(self, maxed):
        if self.b_max:
            self.b_max.set_kind("restore" if maxed else "max")
            self.b_max.setToolTip("Restore" if maxed else "Maximise")
            self.b_max.setAccessibleName("Restore" if maxed else "Maximise")

    def mousePressEvent(self, e):
        if self.csd and e.button() == Qt.MouseButton.LeftButton:
            h = self.win.windowHandle()
            if h:
                h.startSystemMove()
                return
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if self.csd and e.button() == Qt.MouseButton.LeftButton:
            self.win.toggle_maximized()
        else:
            super().mouseDoubleClickEvent(e)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._radius
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), r, r)
        if r:
            sq = QPainterPath()
            sq.addRect(QRectF(0, self.height() / 2, self.width(), self.height() / 2))
            path = path.united(sq)
        p.fillPath(path, self.palette().window().color().darker(112))
        line = QColor(self.palette().text().color())
        line.setAlpha(22)
        p.fillRect(QRectF(0, self.height() - 1, self.width(), 1), line)
