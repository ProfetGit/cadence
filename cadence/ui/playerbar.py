from PyQt6.QtCore import QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..player import Player
from .widgets import (
    ArtLabel, ElidedLabel, IconButton, RoundButton, SeekBar, fmt_time, mute, steady_digits, DEFAULT_ACCENT,
)

CENTER_MAX = 620


class PlayerBar(QWidget):
    openNowPlaying = pyqtSignal()
    lyricsToggled = pyqtSignal(bool)
    miniRequested = pyqtSignal()
    queueRequested = pyqtSignal()
    sleepRequested = pyqtSignal()

    def __init__(self, player: Player, parent=None):
        super().__init__(parent)
        self.p = player
        self._accent = QColor(DEFAULT_ACCENT)
        self._vid = ""
        self._radius = 0
        self._sleeping = False
        self.setFixedHeight(88)
        self.setAutoFillBackground(False)

        self.art = ArtLabel(60, 9)
        self.title = ElidedLabel("Nothing playing")
        f = self.title.font()
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() + 0.5)
        self.title.setFont(f)
        self.artist = ElidedLabel("")
        mute(self.artist)
        self.like = IconButton("heart", "Like", 18, pad=14)
        self.dislike = IconButton("thumb-down", "Dislike", 18, pad=14)

        info = QVBoxLayout()
        info.setSpacing(2)
        info.addStretch()
        info.addWidget(self.title)
        info.addWidget(self.artist)
        info.addStretch()
        left = QHBoxLayout()
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(0)
        left.addWidget(self.art)
        left.addSpacing(12)
        left.addLayout(info, 1)
        left.addSpacing(8)
        left.addWidget(self.like)
        left.addWidget(self.dislike)
        self.leftw = QWidget()
        self.leftw.setLayout(left)

        self.shuffle = IconButton("shuffle", "Shuffle", 18, checkable=True, pad=14)
        self.prev = IconButton("prev", "Previous", 24, pad=10)
        self.prev.set_tip("Previous", "Ctrl+Left")
        self.play = RoundButton(42)
        self.next = IconButton("next", "Next", 24, pad=10)
        self.next.set_tip("Next", "Ctrl+Right")
        self.repeat = IconButton("repeat", "Repeat", 18, checkable=True, pad=14)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch()
        for w in (self.shuffle, self.prev, self.play, self.next, self.repeat):
            buttons.addWidget(w)
        buttons.addStretch()

        self.pos_lbl = QLabel("0:00")
        self.dur_lbl = QLabel("0:00")
        for l in (self.pos_lbl, self.dur_lbl):
            mute(l)
            l.setMinimumWidth(40)
            steady_digits(l)
        self.pos_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.seek = SeekBar("Position in the song", lambda f: fmt_time(f * self.p.duration))
        seekrow = QHBoxLayout()
        seekrow.setSpacing(6)
        seekrow.addWidget(self.pos_lbl)
        seekrow.addWidget(self.seek, 1)
        seekrow.addWidget(self.dur_lbl)

        center = QVBoxLayout()
        center.setContentsMargins(0, 0, 0, 0)
        center.setSpacing(2)
        center.addStretch()
        center.addLayout(buttons)
        center.addLayout(seekrow)
        center.addStretch()
        centerw = QWidget()
        centerw.setLayout(center)

        self.vol_btn = IconButton("volume", "Mute", 18, pad=14)
        self.vol = SeekBar("Volume", lambda f: "%d%%" % round(f * 100))
        self.vol.setFixedWidth(96)
        self.vol_lbl = QLabel("")
        mute(self.vol_lbl)
        steady_digits(self.vol_lbl)
        self.vol_lbl.setFixedWidth(self.vol_lbl.fontMetrics().horizontalAdvance("100%") + 4)
        self.vol_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.queue_btn = IconButton("queue", "Up next", 18, pad=14)
        self.lyrics_btn = IconButton("lyrics", "Lyrics", 18, checkable=True, pad=14)
        self.lyrics_btn.set_tip("Lyrics", "Ctrl+Shift+L")
        self.sleep_btn = IconButton("timer", "Sleep timer", 18, pad=14)
        self.mini_btn = IconButton("pip", "Mini player", 18, pad=14)
        self.mini_btn.set_tip("Mini player", "Ctrl+M")
        right = QHBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(2)
        right.addStretch()
        for w in (self.sleep_btn, self.queue_btn, self.lyrics_btn, self.mini_btn):
            right.addWidget(w)
        right.addSpacing(8)
        for w in (self.vol_btn, self.vol, self.vol_lbl):
            right.addWidget(w)
        self.rightw = QWidget()
        self.rightw.setLayout(right)

        row = QHBoxLayout(self)
        row.setContentsMargins(14, 6, 16, 6)
        row.setSpacing(16)
        row.addWidget(self.leftw)
        row.addWidget(centerw, 1)
        row.addWidget(self.rightw)

        self.play.clicked.connect(self.p.toggle)
        self.next.clicked.connect(self.p.next)
        self.prev.clicked.connect(self.p.prev)
        self.shuffle.clicked.connect(self.p.toggle_shuffle)
        self.repeat.clicked.connect(self.p.cycle_repeat)
        self.like.clicked.connect(self.p.toggle_like)
        self.dislike.clicked.connect(self.p.toggle_dislike)
        self.vol_btn.clicked.connect(self.p.toggle_mute)
        self.vol.moved.connect(self.p.set_volume)
        self.vol.enable_wheel()
        self.vol.wheeled.connect(lambda n: self.p.volume_step(5 * n))
        self.vol.stepped.connect(lambda n: self.p.volume_step(5 * n))
        self.seek.stepped.connect(lambda n: self.p.seek(max(0.0, self.p.position() + 5 * n)))
        self.seek.moved.connect(self._seek_moved)
        self.seek.released.connect(self._seek_released)
        self.art.clicked.connect(self.openNowPlaying)
        self.title.clicked.connect(self.openNowPlaying)
        self.queue_btn.clicked.connect(self.queueRequested)
        self.sleep_btn.clicked.connect(self.sleepRequested)
        self.mini_btn.clicked.connect(self.miniRequested)
        self.lyrics_btn.toggled.connect(self.lyricsToggled)

        self.p.changed.connect(self.refresh)
        self._tick = QTimer(self)
        self._tick.setInterval(250)
        self._tick.timeout.connect(self._update_position)
        self._tick.start()
        self.refresh()

    def set_image(self, img: QImage | None):
        self.art.set_image(img)

    def set_radius(self, r):
        self._radius = r
        self.update()

    def set_accent(self, c: QColor):
        self._accent = QColor(c)
        self.seek.set_accent(c)
        self.vol.set_accent(c)
        for b in (self.shuffle, self.repeat, self.lyrics_btn):
            b.set_accent(c)
        if self._sleeping:
            self.sleep_btn.set_glyph("timer", self._accent)
        self.refresh()
        self.update()

    def _seek_moved(self, frac):
        self.pos_lbl.setText(fmt_time(frac * self.p.duration))

    def _seek_released(self, frac):
        if self.p.duration > 0 and not self.p.is_ad:
            self.p.seek(frac * self.p.duration)

    def _update_position(self):
        if self.seek.dragging or not self.isVisible():
            return
        d = self.p.duration
        pos = self.p.position()
        self.pos_lbl.setText(fmt_time(pos))
        self.seek.set_value(pos / d if d > 0 else 0.0)

    def refresh(self):
        p = self.p
        has = p.available
        if p.video_id != self._vid:
            self._vid = p.video_id
            self.seek.cancel_drag()
        rate = has and not p.is_ad
        self.art.set_active(has)
        self.title.setText(p.display_title if has else "Nothing playing")
        self.title.setCursor(Qt.CursorShape.PointingHandCursor if has else Qt.CursorShape.ArrowCursor)
        self.artist.setText("Your music continues after this" if p.is_ad else p.artist if has
                            else "Pick a song to get started")
        self.dur_lbl.setText(fmt_time(p.duration))
        self.play.set_playing(p.playing)
        liked, disliked = rate and p.like == "LIKE", rate and p.like == "DISLIKE"
        self.like.set_glyph("heart-fill" if liked else "heart", self._accent if liked else None)
        self.like.set_tip("Remove like" if liked else "Like")
        self.dislike.set_glyph("thumb-down-fill" if disliked else "thumb-down", self._accent if disliked else None)
        self.dislike.set_tip("Remove dislike" if disliked else "Dislike")
        self.shuffle.setChecked(p.shuffle)
        self.shuffle.set_tip("Shuffle: on" if p.shuffle else "Shuffle: off")
        self.repeat.setChecked(p.repeat != "NONE")
        self.repeat.set_glyph("repeat-one" if p.repeat == "ONE" else "repeat")
        self.repeat.set_tip({"NONE": "Repeat: off", "ALL": "Repeat: all", "ONE": "Repeat: one"}[p.repeat])
        vol = 0.0 if p.muted else p.volume
        if not self.vol.dragging:
            self.vol.set_value(vol)
        self.vol_lbl.setText("%d%%" % round(vol * 100))
        self.vol_btn.set_tip("Unmute" if vol <= 0.001 else "Mute")
        self.vol_btn.set_glyph("volume-off" if vol <= 0.001 else "volume-low" if vol < 0.5 else "volume")
        for w in (self.play, self.next, self.prev, self.shuffle, self.repeat):
            w.setEnabled(has)
        self.like.setEnabled(rate)
        self.dislike.setEnabled(rate)
        self.next.setEnabled(has and p.can_next)
        self.prev.setEnabled(has and p.can_prev)
        self.seek.setEnabled(has and p.duration > 0 and not p.is_ad)
        self._update_position()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._arrange()

    def _arrange(self):
        """Equal sides keep Play in the middle. When space runs out, the least used buttons go before the title does."""
        w = self.width()
        roomy, tight = w >= 1100, w < 900
        self.vol.setFixedWidth(130 if roomy else 96 if not tight else 84)
        self.vol_lbl.setVisible(roomy)
        self.dislike.setVisible(not tight)
        self.sleep_btn.setVisible(not tight or self._sleeping)
        self.mini_btn.setVisible(not tight or not self._sleeping)
        inner = w - 62
        side = max(int(w * 0.29), (inner - CENTER_MAX) // 2, 352 if roomy else 244 if tight else 282)
        self.leftw.setFixedWidth(side)
        self.rightw.setFixedWidth(side)

    def set_sleep(self, active, text=""):
        self.sleep_btn.set_glyph("timer", self._accent if active else None)
        self.sleep_btn.set_tip("Sleep timer: " + text if active else "Sleep timer")
        if active != self._sleeping:
            self._sleeping = active
            self._arrange()

    def wheelEvent(self, e):
        """The mute button and the number scroll the volume too, not just the thin line."""
        if e.position().x() >= self.vol_btn.mapTo(self, self.vol_btn.rect().topLeft()).x():
            self.vol.wheelEvent(e)
        else:
            super().wheelEvent(e)

    def showEvent(self, e):
        super().showEvent(e)
        self._update_position()

    def paintEvent(self, e):
        pnt = QPainter(self)
        pnt.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._radius
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), r, r)
        if r:
            sq = QPainterPath()
            sq.addRect(QRectF(0, 0, self.width(), self.height() / 2))
            path = path.united(sq)
        pnt.setClipPath(path)
        base = self.palette().window().color()
        pnt.fillRect(self.rect(), base.darker(112))
        g = QLinearGradient(0, 0, self.width() * 0.55, 0)
        c1 = QColor(self._accent)
        c1.setAlpha(34)
        c2 = QColor(self._accent)
        c2.setAlpha(0)
        g.setColorAt(0, c1)
        g.setColorAt(1, c2)
        pnt.fillRect(self.rect(), g)
        line = QColor(self.palette().text().color())
        line.setAlpha(26)
        pnt.fillRect(QRectF(0, 0, self.width(), 1), line)
