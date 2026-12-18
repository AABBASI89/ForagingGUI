# offline_tracking.py
#
# Re-tracks a recorded session against its saved background image.
# Uses the same detection code as live tracking (TrackingThread), so the
# results match what live tracking would have produced.

from PyQt5.QtCore import QThread, pyqtSignal

import csv
import os

import cv2

import config

from tracking import TrackingThread
from ffmpeg_writer import FFmpegWriter
from session_files import stamped, updated


def find_video(folder, stamp=""):
    """
    The session video: camera_<stamp>.mp4, the .recording.mkv left behind
    if the session ended abnormally, or .avi from older recordings.
    stamp is the session start time in the file names ("" for older
    sessions without one).
    """

    video = stamped(config.VIDEO_FILENAME, stamp)

    base = os.path.splitext(video)[0]

    for name in (
        video,
        base + ".recording.mkv",
        base + ".avi"
    ):

        path = os.path.join(folder, name)

        if os.path.isfile(path):
            return path

    return None


def check_folder(folder, stamp=""):
    """
    Returns (background, video, tracking) paths of one session, or raises
    ValueError naming what is missing.
    """

    background_name = stamped(config.BACKGROUND_FILENAME, stamp)
    tracking_name = stamped(config.TRACKING_FILENAME, stamp)

    background = os.path.join(folder, background_name)
    tracking = os.path.join(folder, tracking_name)
    video = find_video(folder, stamp)

    missing = []

    if not os.path.isfile(background):
        missing.append(background_name)

    if video is None:
        missing.append("camera video (.mp4 / .avi)")

    if not os.path.isfile(tracking):
        missing.append(tracking_name)

    if missing:
        raise ValueError("Missing in the folder: " + ", ".join(missing))

    return background, video, tracking


class OfflineTrackingThread(QThread):

    progress = pyqtSignal(int, int)     # frames done, total frames

    frame_ready = pyqtSignal(object)    # annotated BGR frame (preview)

    finished_ok = pyqtSignal(str)       # message
    failed = pyqtSignal(str)

    def __init__(
        self,
        folder,
        settings,
        roi1=None,
        roi2=None,
        stamp=""
    ):
        """
        stamp: session start time in the file names ("" = older session).
        settings: dict with THRESHOLD, MIN_CONTOUR_AREA, MAX_CONTOUR_AREA,
        DETECTION_SCALE, BRIGHTNESS_COMP, MORPH_KERNEL_SIZE, BODY_OPEN_SIZE,
        TRACK_POLARITY.
        """

        super().__init__()

        self.folder = folder
        self.settings = settings
        self.roi1 = roi1
        self.roi2 = roi2
        self.stamp = stamp

        self.running = False

    def stop(self):
        self.running = False

    def run(self):

        self.running = True

        try:

            self.process()

        except Exception as e:

            self.failed.emit(str(e))

    def process(self):

        background_path, video_path, tracking_path = check_folder(
            self.folder,
            self.stamp
        )

        updated_video = updated(config.VIDEO_FILENAME, self.stamp)
        updated_tracking = updated(config.TRACKING_FILENAME, self.stamp)

        s = self.settings

        # No camera: only the detection helpers are used
        tracker = TrackingThread(
            None,
            threshold=s["THRESHOLD"],
            min_contour_area=s["MIN_CONTOUR_AREA"],
            max_contour_area=s["MAX_CONTOUR_AREA"],
            polarity=s["TRACK_POLARITY"],
            kernel_size=s["MORPH_KERNEL_SIZE"],
            body_open_size=s["BODY_OPEN_SIZE"],
            detection_scale=s["DETECTION_SCALE"],
            brightness_comp=s["BRIGHTNESS_COMP"]
        )

        background = cv2.imread(background_path, cv2.IMREAD_GRAYSCALE)

        if background is None:
            raise RuntimeError("Could not read the background image.")

        tracker.background = background

        with open(tracking_path, newline="") as f:

            rows = list(csv.reader(f))

        if len(rows) < 2:
            raise RuntimeError("tracking.csv has no data rows.")

        header, data = rows[0], rows[1:]

        try:

            i_frame = header.index("Frame")
            i_tracked = header.index("Tracked")
            i_x = header.index("X")
            i_y = header.index("Y")

        except ValueError:

            raise RuntimeError(
                "tracking.csv needs Frame, Tracked, X and Y columns."
            )

        cap = cv2.VideoCapture(video_path)

        if not cap.isOpened():
            raise RuntimeError("Could not open the video file.")

        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = cap.get(cv2.CAP_PROP_FPS) or config.CAMERA_FPS
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or len(data)

        if background.shape != (height, width):

            raise RuntimeError(
                f"Background is {background.shape[1]}x{background.shape[0]} "
                f"but the video is {width}x{height}."
            )

        by_frame = {}

        for row in data:

            try:
                by_frame[int(row[i_frame])] = row
            except (ValueError, IndexError):
                pass

        out_video = os.path.join(self.folder, updated_video)

        writer = FFmpegWriter(out_video, fps, width, height, True)

        if not writer.isOpened():

            cap.release()

            raise RuntimeError(
                "Could not open the updated video for writing. "
                f"{writer.error or ''}"
            )

        n = 0
        updated = 0

        while self.running:

            ok, frame = cap.read()

            if not ok:
                break

            n += 1

            gray = (
                frame
                if frame.ndim == 2
                else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            )

            small = tracker.downscale(gray)

            th, _ = tracker.segment(
                small,
                tracker.small_background(small.shape)
            )

            cx, cy, _ = tracker.find_object(
                th,
                gray.shape[1] / small.shape[1],
                gray.shape[0] / small.shape[0]
            )

            row = by_frame.get(n)

            if row is not None:

                row[i_tracked] = str(cx is not None)
                row[i_x] = str(cx if cx is not None else -1)
                row[i_y] = str(cy if cy is not None else -1)

                updated += 1

            out = frame if frame.ndim == 3 else cv2.cvtColor(
                frame, cv2.COLOR_GRAY2BGR
            )

            out = out.copy()

            for roi, color in (
                (self.roi1, (0, 255, 0)),
                (self.roi2, (0, 0, 255))
            ):

                if roi:

                    rx, ry, w, h = roi

                    cv2.rectangle(
                        out, (rx, ry), (rx + w, ry + h), color, 2
                    )

            if cx is not None:

                cv2.circle(out, (cx, cy), 10, (255, 0, 0), -1)

            cv2.putText(
                out,
                f"Frame: {n}",
                (20, 40),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (255, 255, 0),
                2
            )

            writer.write(out)

            if n % 10 == 0:

                self.progress.emit(n, total)

                if n % 30 == 0:
                    self.frame_ready.emit(out)

        cap.release()

        writer.release()

        if not self.running:

            self.failed.emit("Offline tracking cancelled.")

            return

        out_csv = os.path.join(self.folder, updated_tracking)

        with open(out_csv, "w", newline="") as f:

            w = csv.writer(f)

            w.writerow(header)
            w.writerows(data)

        self.progress.emit(n, total)

        message = (
            f"Tracked {n} video frames ({updated} of {len(data)} "
            f"tracking.csv rows updated).\n\n"
            f"{updated_tracking}\n{updated_video}"
        )

        if n != len(data):

            message += (
                f"\n\nWarning: the video has {n} frames but "
                f"tracking.csv has {len(data)} rows."
            )

        if writer.error:

            message += f"\n\nVideo warning: {writer.error}"

        self.finished_ok.emit(message)
