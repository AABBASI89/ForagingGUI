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
import re
import sys


def add_missing_settings(user_path, default_path):
    """
    A config.py left next to the exe by an older version lacks settings
    added since. Append the missing simple `NAME = value` lines from the
    bundled default so the new version starts. Existing values are never
    touched, and nothing is written unless the result still compiles.
    """

    name = re.compile(r"^([A-Z][A-Z0-9_]*)[ \t]*=", re.MULTILINE)

    with open(user_path, newline="", encoding="utf-8") as f:
        text = f.read()

    have = set(name.findall(text))

    with open(default_path, newline="", encoding="utf-8") as f:
        default_lines = f.read().splitlines()

    missing = []

    for line in default_lines:

        m = name.match(line)

        if (
            m
            and m.group(1) not in have
            and line.count("(") == line.count(")")
            and line.count("[") == line.count("]")
        ):

            missing.append(line)

    if not missing:
        return

    eol = "\r\n" if "\r\n" in text else "\n"

    new_text = (
        text.rstrip("\r\n")
        + eol + eol
        + "# Added automatically by a newer Mousetrack.exe"
        + eol
        + eol.join(missing)
        + eol
    )

    try:
        compile(new_text, user_path, "exec")
    except SyntaxError:
        return

    with open(user_path, "w", newline="", encoding="utf-8") as f:
        f.write(new_text)


if getattr(sys, "frozen", False):

    EXE_DIR = os.path.dirname(os.path.abspath(sys.executable))

    config_path = os.path.join(EXE_DIR, "config.py")

    default_config = os.path.join(sys._MEIPASS, "config_default.py")

    if not os.path.isfile(config_path):

        import shutil

        shutil.copyfile(default_config, config_path)

    else:

        try:
            add_missing_settings(config_path, default_config)
        except OSError:
            pass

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
