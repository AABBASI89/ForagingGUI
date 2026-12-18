# session_files.py
#
# File naming for a recorded session.
#
# Layout:  <save dir> / <mouse ID> / <yyyymmdd> / <name>_<yyyymmdd_HHMMSS>.<ext>
#
# Every file of a session carries the session start time, so several
# sessions of the same day can share the date folder. Older sessions
# (plain camera.mp4, tracking.csv, ...) have an empty stamp.

import os
import re

import config


# Session types: tracking is always on; fiber photometry adds the sync TTL
# to the TDT at the start, optostim adds the opto TTL triggers.
SESSION_TYPES = (
    ("tracking", "Tracking only"),
    ("photometry", "Tracking + Fiber photometry"),
    ("opto", "Tracking + Optostim"),
    ("photometry_opto", "Tracking + Fiber photometry + Optostim"),
)

DEFAULT_SESSION_TYPE = "tracking"


def valid_session_type(key):
    """
    key if it is a known session type, else the default (tracking only).
    """

    return key if key in dict(SESSION_TYPES) else DEFAULT_SESSION_TYPE


def uses_photometry(session_type):
    return "photometry" in session_type


def uses_opto(session_type):
    return "opto" in session_type


def stamped(filename, stamp):
    """
    camera.mp4 + 20261209_114614 -> camera_20261209_114614.mp4
    """

    if not stamp:
        return filename

    base, ext = os.path.splitext(filename)

    return f"{base}_{stamp}{ext}"


def updated(filename, stamp):
    """
    Offline-tracking output name:
    tracking.csv + 20261209_114614 -> tracking_20261209_114614_updated.csv
    """

    base, ext = os.path.splitext(filename)

    return f"{base}_{stamp}_updated{ext}" if stamp else f"{base}_updated{ext}"


def stamp_from_tracking(path):
    """
    Session stamp of an original tracking csv ("" for an older session
    without one), or None if the file is not an original tracking csv
    (e.g. an offline-tracking result).
    """

    base, ext = os.path.splitext(config.TRACKING_FILENAME)

    m = re.fullmatch(
        re.escape(base)
        + r"(?:_(\d+(?:_\d+)*))?"
        + re.escape(ext),
        os.path.basename(path),
        re.IGNORECASE
    )

    if m is None:
        return None

    return m.group(1) or ""


def invalid_mouse_id(mouse_id):
    """
    Reason a mouse ID can't be used as a folder name, or None if it can.
    """

    if not mouse_id:
        return "Please enter a mouse ID."

    if re.search(r'[<>:"/\\|?*\x00-\x1f]', mouse_id):

        return (
            "The mouse ID can't contain any of these characters:\n"
            '< > : " / \\ | ? *'
        )

    if mouse_id != mouse_id.rstrip(" .") or mouse_id in (".", ".."):

        return "The mouse ID can't end with a space or a dot."

    return None
