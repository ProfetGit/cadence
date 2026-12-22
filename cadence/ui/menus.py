from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QMenu

from ..sleep import SleepTimer
from .widgets import glyph_icon


def populate_sleep_menu(menu: QMenu, sleep: SleepTimer):
    menu.clear()
    if sleep.active:
        left = sleep.describe()
        now = menu.addAction("Stops at the end of this song" if left == "End of track" else "Stops in " + left[:-5])
        now.setEnabled(False)
        menu.addAction("Turn off the timer", sleep.cancel)
        menu.addSeparator()
    for m in (15, 30, 45, 60, 90):
        a = QAction("%d minutes" % m, menu)
        a.triggered.connect(lambda _=False, m=m: sleep.start(m))
        menu.addAction(a)
    menu.addAction("End of this song", sleep.start_end_of_track)


def make_sleep_menu(parent, sleep: SleepTimer, title="Sleep timer") -> QMenu:
    m = QMenu(title, parent)
    m.setIcon(glyph_icon("timer"))
    m.aboutToShow.connect(lambda: populate_sleep_menu(m, sleep))
    populate_sleep_menu(m, sleep)
    return m
