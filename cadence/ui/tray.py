from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QMenu, QSystemTrayIcon

from .menus import make_sleep_menu
from .widgets import glyph_icon, themed


class Tray(QSystemTrayIcon):
    def __init__(self, app, icon):
        super().__init__(icon)
        self.app = app
        self._liked = False
        p = app.player
        menu = QMenu()
        self.now = QAction("Nothing playing")
        self.now.triggered.connect(app.show_window)
        menu.addAction(self.now)
        menu.addSeparator()
        self.a_play = menu.addAction(themed("media-playback-start"), "Play", p.toggle)
        self.a_prev = menu.addAction(themed("media-skip-backward"), "Previous", p.prev)
        self.a_next = menu.addAction(themed("media-skip-forward"), "Next", p.next)
        self.a_like = menu.addAction(glyph_icon("heart"), "Like", p.toggle_like)
        menu.addSeparator()
        menu.addAction(glyph_icon("pip"), "Mini player", app.toggle_mini)
        self.sleep_menu = make_sleep_menu(menu, app.sleep)
        menu.addMenu(self.sleep_menu)
        menu.addSeparator()
        menu.addAction(app.icon, "Open Cadence", app.show_window)
        menu.addAction(glyph_icon("settings"), "Settings…", app.open_settings)
        menu.addAction(glyph_icon("quit"), "Quit", app.quit)
        self.setContextMenu(menu)
        self._menu = menu
        self.activated.connect(self._activated)
        p.changed.connect(self.refresh)
        self.refresh()

    def _activated(self, reason):
        R = QSystemTrayIcon.ActivationReason
        if reason == R.Trigger:
            self.app.toggle_window()
        elif reason == R.MiddleClick:
            self.app.player.toggle()

    def refresh(self):
        p = self.app.player
        if p.available:
            line = "%s — %s" % (p.display_title, p.artist) if p.artist else p.display_title
        else:
            line = "Nothing playing"
        short = line if len(line) <= 44 else line[:43].rstrip() + "…"
        self.now.setText(short.replace("&", "&&"))
        self.now.setEnabled(p.available)
        self.setToolTip(line)
        self.a_play.setText("Pause" if p.playing else "Play")
        self.a_play.setIcon(themed("media-playback-pause" if p.playing else "media-playback-start"))
        liked = p.like == "LIKE" and not p.is_ad
        if liked != self._liked:
            self._liked = liked
            self.a_like.setText("Remove like" if liked else "Like")
            self.a_like.setIcon(glyph_icon("heart-fill" if liked else "heart"))
        self.a_play.setEnabled(p.available)
        self.a_prev.setEnabled(p.available and p.can_prev)
        self.a_next.setEnabled(p.available and p.can_next)
        self.a_like.setEnabled(p.available and not p.is_ad)
