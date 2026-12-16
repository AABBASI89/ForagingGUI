# launcher.py
#
# Entry point of the standalone Mousetrack.exe (see mousetrack.spec).
#
# config.py is NOT frozen into the exe: the app edits it in place
# ("Save as defaults") and keeps Data/ next to it. The exe carries a default
# copy and writes it next to Mousetrack.exe on first run, then imports it
# from there.

import ctypes
import os
import sys

if getattr(sys, "frozen", False):

    EXE_DIR = os.path.dirname(os.path.abspath(sys.executable))

    config_path = os.path.join(EXE_DIR, "config.py")

    if not os.path.isfile(config_path):

        import shutil

        shutil.copyfile(
            os.path.join(sys._MEIPASS, "config_default.py"),
            config_path
        )

    sys.path.insert(0, EXE_DIR)

    ICON_PATH = os.path.join(sys._MEIPASS, "ICON_Mousetrack.png")

else:

    ICON_PATH = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "ICON_Mousetrack.png"
    )

from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QApplication

import main


if __name__ == "__main__":

    # Own taskbar identity (otherwise Windows groups it under python/exe)
    try:

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "Mousetrack.ForagingGUI"
        )

    except (AttributeError, OSError):
        pass

    app = QApplication(sys.argv)

    app.setWindowIcon(QIcon(ICON_PATH))

    win = main.MainWindow()

    win.show()

    sys.exit(app.exec())
