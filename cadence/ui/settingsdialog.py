import logging
import os
import shutil
from pathlib import Path

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget,
)

from .. import paths
from .widgets import mute

log = logging.getLogger("cadence.settings")
IN_FLATPAK = bool(os.environ.get("FLATPAK_ID"))


def _autostart_file() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "autostart" / "cadence.desktop"


def autostart_enabled() -> bool:
    """The file is the truth: the entry can also be removed in the desktop's own autostart settings."""
    try:
        text = _autostart_file().read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return False
    return "hidden=true" not in text.replace(" ", "").splitlines()


def set_autostart(on: bool, hidden: bool = True):
    f = _autostart_file()
    if not on:
        try:
            f.unlink()
        except OSError:
            pass
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    exe = shutil.which("cadence-music") or shutil.which("cadence") or str(Path.home() / ".local/bin/cadence")
    f.write_text(
        "[Desktop Entry]\nType=Application\nName=Cadence\nComment=YouTube Music for Linux\n"
        f"Exec=\"{exe}\"{' --hidden' if hidden else ''}\nIcon=cadence\nTerminal=false\nX-GNOME-Autostart-enabled=true\n"
    )


class Page(QWidget):
    """One settings tab: headed groups of rows, each with an optional line saying what it does."""

    INDENT = 28

    def __init__(self):
        super().__init__()
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(22, 18, 22, 20)
        self.lay.setSpacing(0)

    def group(self, title):
        if self.lay.count():
            self.lay.addSpacing(20)
        lab = QLabel(title)
        f = lab.font()
        f.setBold(True)
        lab.setFont(f)
        self.lay.addWidget(lab)
        self.lay.addSpacing(6)

    def note(self, text, indent=0, links=False):
        lab = QLabel(text)
        lab.setWordWrap(True)
        mute(lab)
        lab.setContentsMargins(indent, 0, 0, 4)
        lab.setOpenExternalLinks(links)
        self.lay.addWidget(lab)
        return lab

    def check(self, box, about="", sub=False):
        """`sub`: an option that only matters while the one above it is on."""
        row = QHBoxLayout()
        row.setContentsMargins(self.INDENT if sub else 0, 4, 0, 4)
        row.addWidget(box)
        row.addStretch()
        self.lay.addLayout(row)
        if about:
            box.setAccessibleDescription(about)
            self.note(about, self.INDENT * (2 if sub else 1))
        return box

    def field(self, text, w, about="", stretch=False):
        row = QHBoxLayout()
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(12)
        lab = QLabel(text)
        lab.setBuddy(w)
        row.addWidget(lab)
        if not stretch:
            row.addStretch()
        row.addWidget(w, 1 if stretch else 0)
        self.lay.addLayout(row)
        if about:
            self.note(about)
        return w

    def done(self):
        self.lay.addStretch()
        return self


class SettingsDialog(QDialog):
    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.s = app.settings
        self.setWindowTitle("Cadence Settings")
        self.setMinimumWidth(560)
        tabs = QTabWidget()
        tabs.addTab(self._general(), "General")
        tabs.addTab(self._appearance(), "Appearance")
        tabs.addTab(self._integrations(), "Lyrics && services")
        tabs.addTab(self._data(), "Account && data")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setIcon(QIcon())
        buttons.rejected.connect(self.accept)
        foot = QHBoxLayout()
        saved = QLabel("Changes are saved right away.")
        mute(saved)
        foot.setContentsMargins(6, 0, 0, 0)
        foot.addWidget(saved)
        foot.addStretch()
        foot.addWidget(buttons)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)
        lay.addWidget(tabs)
        lay.addLayout(foot)

    def _bind_check(self, key, text, tip="", after=None):
        c = QCheckBox(text)
        c.setChecked(self.s[key])
        if tip:
            c.setToolTip(tip)

        def toggled(v):
            self.s[key] = v
            if after:
                after(v)
        c.toggled.connect(toggled)
        return c

    @staticmethod
    def _depends(child, parent):
        child.setEnabled(parent.isChecked())
        parent.toggled.connect(child.setEnabled)

    @staticmethod
    def _percent(lo, hi, step, value, name):
        b = QSpinBox()
        b.setRange(lo, hi)
        b.setSingleStep(step)
        b.setSuffix(" %")
        b.setFixedWidth(110)
        b.setAccessibleName(name)
        b.setValue(value)
        return b

    def _general(self):
        g = Page()
        g.group("Starting and closing")
        self.s["autostart"] = autostart_enabled()
        auto = g.check(self._bind_check("autostart", "Start Cadence when I log in",
                                        after=lambda _: self._write_autostart()))
        quiet = g.check(self._bind_check("start_hidden", "Start in the tray, without opening the window",
                                         tip="Only for the start at login. Opening Cadence yourself always shows the window.",
                                         after=lambda _: self._write_autostart()), sub=True)
        self._depends(quiet, auto)
        if IN_FLATPAK:
            auto.setEnabled(False)
            auto.setToolTip("In the Flatpak version, add Cadence in your desktop's own autostart settings.")
        g.check(self._bind_check("close_to_tray", "Keep playing in the tray when I close the window"))
        g.check(self._bind_check("restore_last", "Reopen the page I was on"))
        g.check(self._bind_check("resume_playing", "Continue playing when Cadence opens"),
                "When off, Cadence always starts paused.")
        g.group("Notifications")
        note = g.check(self._bind_check("notifications", "Show each new song in a notification"))
        self._depends(g.check(self._bind_check("notify_only_unfocused", "Only while I'm using another window"), sub=True),
                      note)
        g.group("Keyboard")
        step = self._percent(1, 25, 1, self.s["volume_step"], "Volume step")
        step.valueChanged.connect(lambda v: self.s.set("volume_step", v))
        g.field("Volume step for Ctrl+Up and Ctrl+Down", step)
        return g.done()

    def _write_autostart(self):
        if IN_FLATPAK:
            return
        try:
            set_autostart(self.s["autostart"], self.s["start_hidden"])
        except OSError as e:
            log.warning("could not write the autostart entry: %s", e)
            QMessageBox.warning(self, "Start at login", "Couldn't change whether Cadence starts at login.\n\n%s" % e)

    def _appearance(self):
        g = Page()
        g.group("Window")
        g.check(self._bind_check("auto_accent", "Colour the controls to match the album cover",
                                 after=lambda v: self.app.refresh_accent()))
        g.check(self._bind_check("custom_titlebar", "Slim title bar with rounded corners"),
                "Takes effect the next time Cadence starts.")
        g.check(self._bind_check("native_bar", "Cadence's own player bar", after=lambda v: self.app.apply_theme()),
                "When off, YouTube Music's bar is used instead.")
        g.group("YouTube Music page")
        g.check(self._bind_check("hide_web_logo", "Hide the YouTube Music logo", after=lambda v: self.app.apply_theme()))
        zoom = self._percent(50, 300, 10, round(self.s["zoom"] * 100), "Page zoom")
        zoom.valueChanged.connect(lambda v: self.app.set_zoom(v / 100))

        def follow(key):
            if key == "zoom":
                zoom.blockSignals(True)
                zoom.setValue(round(self.s["zoom"] * 100))
                zoom.blockSignals(False)
        self.s.changed.connect(follow)
        self.destroyed.connect(lambda: self.s.changed.disconnect(follow))
        g.field("Zoom", zoom)
        return g.done()

    def _integrations(self):
        g = Page()
        g.group("Lyrics")
        g.check(self._bind_check("lyrics_enabled", "Show lyrics that follow the song",
                                 after=lambda _: self.app.fetch_lyrics()),
                "Looks songs up on lrclib.net by title, artist, album and length, only while lyrics are open.")
        g.group("ListenBrainz")
        on = g.check(self._bind_check("scrobble", "Save what I listen to"))
        tok = QLineEdit(self.s["listenbrainz_token"])
        tok.setEchoMode(QLineEdit.EchoMode.Password)
        tok.setPlaceholderText("Paste your token here")
        tok.editingFinished.connect(lambda: self.s.set("listenbrainz_token", tok.text().strip()))
        self._depends(g.field("Token", tok, stretch=True), on)
        g.note('Nothing is sent without a token. <a style="color:%s" href="https://listenbrainz.org/settings/">'
               'Get yours from ListenBrainz</a>.' % self.palette().text().color().name(), links=True)
        g.group("Desktop")
        g.check(self._bind_check("status_file", "Share the current song with desktop widgets",
                                 tip=str(paths.STATUS_FILE)),
                "Needed by the Cadence Now Playing widget. Media keys, the lock screen and KDE Connect always work.")
        return g.done()

    def _data(self):
        g = Page()
        g.group("Account")
        g.note("To sign in or switch accounts, use the menu at the top right of the YouTube Music page.")
        g.field("Sign out and forget this account", self._button("Sign out…", self._sign_out))
        g.group("Storage")
        self._cache_btn = self._button("Clear", self._clear_cache)
        g.field("Temporary page files", self._cache_btn, "Safe to clear. You stay signed in.")
        g.group("Troubleshooting")
        g.field("Settings folder", self._button("Open", lambda: self.app.open_path(paths.CONFIG), "Open settings folder"))
        g.field("Log file", self._button("Open", lambda: self.app.open_path(paths.LOG_FILE), "Open log file"))
        return g.done()

    @staticmethod
    def _button(text, fn, name=""):
        b = QPushButton(text)
        b.setMinimumWidth(110)
        b.setAutoDefault(False)
        b.setAccessibleName(name or text)
        b.clicked.connect(lambda _=False: fn())
        return b

    def _clear_cache(self):
        self.app.clear_cache()
        self._cache_btn.setText("Cleared")
        self._cache_btn.setEnabled(False)

    def _sign_out(self):
        box = QMessageBox(QMessageBox.Icon.Question, "Sign out", "Sign out of YouTube Music?", parent=self)
        box.setInformativeText("This removes your Google sign-in from Cadence. Your music and playlists are not touched.")
        out = box.addButton("Sign out", QMessageBox.ButtonRole.DestructiveRole)
        stay = box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(stay)
        box.exec()
        if box.clickedButton() is out:
            self.app.sign_out()
