import sys
import cv2
import numpy as np
import pandas as pd
import datetime
import os
import re
import csv
import time

from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QSizePolicy,
    QPushButton,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QMessageBox,
    QFileDialog,
    QLineEdit,
    QCheckBox,
    QButtonGroup
)

from PyQt5.QtGui import (
    QImage,
    QPixmap
)

from PyQt5.QtCore import (
    Qt,
    QThread,
    QTimer,
    pyqtSignal
)

import config

from camera import SpinnakerCamera
from tracking import TrackingThread
from bpod_valve import BpodValve
from roi_video_widget import VideoWidget
from recorder import RecorderThread
from ffmpeg_writer import FFmpegWriter
from settings_panel import SettingsPanel
from ir_test_dialog import IRTestDialog
from config_writer import update_config_file
import offline_tracking
import session_files

# =====================================================
# PREVIEW THREAD
# =====================================================

class PreviewThread(QThread):

    frame_ready = pyqtSignal(np.ndarray)

    error = pyqtSignal(str)

    def __init__(
        self,
        camera,
        interval=config.DISPLAY_INTERVAL_S
    ):

        super().__init__()

        self.camera = camera

        self.interval = interval

        self.running = False

    def run(self):

        self.running = True

        last_emit = 0

        while self.running:

            try:

                frame = self.camera.get_frame()

            except Exception as e:

                self.error.emit(str(e))

                break

            if frame is None:
                continue

            #
            # Throttle: the GUI thread cannot keep up with full rate
            #
            now = time.time()

            if now - last_emit < self.interval:
                continue

            last_emit = now

            self.frame_ready.emit(frame)

    def stop(self):

        self.running = False

# =====================================================
# MAIN WINDOW
# =====================================================

class MainWindow(QMainWindow):

    # Emitted from the valve worker thread; delivered in the GUI thread
    valve_event = pyqtSignal(str, str)

    def __init__(self):

        super().__init__()

        # =====================================
        # Hardware
        # =====================================

        self.camera = None
        self.tracker = None
        self.valve = None
        self.ir_dialog = None

        # =====================================
        # Preview
        # =====================================

        self.preview_thread = None
        self.preview_running = False

        # =====================================
        # Tracking Data
        # =====================================

        self.background = None

        self.last_frame = None
        self.last_threshold = None

        self.roi1 = None
        self.roi2 = None

        self.rewards = 0

        # Completed trials this experiment, and why it was stopped
        self.trials_done = 0
        self.last_trial = False
        self.stop_reason = ""

        self.session_timer = QTimer(self)
        self.session_timer.setSingleShot(True)
        self.session_timer.timeout.connect(self.on_time_limit)

        # =====================================
        # Recording
        # =====================================

        self.video_writer = None
        self.recorder = None

        # =====================================
        # Session Files (None when no experiment is running)
        # =====================================

        self.session_folder = None
        self.session_stamp = ""

        self.events_file = None
        self.roi_file = None
        self.tracking_file = None

        self.tracking_fh = None
        self.tracking_writer = None
        self.tracking_rows = 0

        # =====================================
        # User Settings (defaults from config.py)
        # =====================================

        self.BPOD_PORT = config.BPOD_PORT
        self.BPOD_VALVE = config.BPOD_VALVE

        self.CAMERA_FPS = config.CAMERA_FPS
        self.EXPOSURE_US = config.EXPOSURE_US
        self.GAIN = config.GAIN

        self.THRESHOLD = config.THRESHOLD
        self.MIN_CONTOUR_AREA = config.MIN_CONTOUR_AREA
        self.MAX_CONTOUR_AREA = config.MAX_CONTOUR_AREA

        self.DETECTION_SCALE = config.DETECTION_SCALE
        self.BRIGHTNESS_COMP = config.BRIGHTNESS_COMP
        self.MORPH_KERNEL_SIZE = config.MORPH_KERNEL_SIZE
        self.BODY_OPEN_SIZE = config.BODY_OPEN_SIZE
        self.TRACK_POLARITY = config.TRACK_POLARITY
        self.TRACK_LOST_GRACE_S = config.TRACK_LOST_GRACE_S

        self.DWELL_TIME = config.DWELL_TIME_S
        self.REWARD_LOCKOUT = config.REWARD_LOCKOUT_S

        self.TOTAL_TRIALS = config.TOTAL_TRIALS
        self.MAX_SESSION_HOURS = config.MAX_SESSION_HOURS

        self.VALVE_OPEN_MS = config.VALVE_OPEN_MS
        self.OPTO_TTL_MS = config.OPTO_TTL_MS
        self.CALIBRATE_PULSES = config.CALIBRATE_PULSES
        self.NUM_BACKGROUND_FRAMES = config.NUM_BACKGROUND_FRAMES

        # =====================================
        # Build GUI
        # =====================================

        self.setup_ui()

    # =====================================================
    # UI
    # =====================================================

    def setup_ui(self):

        self.setWindowTitle(
            "Mousetrack"
        )

        # =====================================
        # Video Widgets
        # =====================================

        self.videoWidget = VideoWidget()

        self.thresholdWidget = VideoWidget()

        for widget in (self.videoWidget, self.thresholdWidget):

            widget.setMinimumSize(
                *config.DISPLAY_MIN_SIZE
            )

            #
            # Ignore the pixmap's size hint, otherwise a large frame
            # forces the label (and window) to grow over the buttons
            #
            widget.setSizePolicy(
                QSizePolicy.Ignored,
                QSizePolicy.Ignored
            )

            widget.setScaledContents(
                False
            )

            widget.setAlignment(
                Qt.AlignCenter
            )

        # =====================================
        # Status Labels
        # =====================================

        self.statusLabel = QLabel(
            "System Not Initialized"
        )

        self.rewardLabel = QLabel(
            "Rewards: 0"
        )

        self.trialLabel = QLabel(
            f"Trials: 0 / {self.TOTAL_TRIALS}"
        )

        self.fpsLabel = QLabel(
            "FPS: 0"
        )

        # =====================================
        # Save Path
        # =====================================

        self.mouseEdit = QLineEdit()

        self.mouseEdit.setPlaceholderText(
            "e.g. 12087_WT"
        )

        self.mouseEdit.setMaximumWidth(160)

        self.mouseEdit.setToolTip(
            "Files are saved in <save directory> / <mouse ID> / <date>"
        )

        self.pathEdit = QLineEdit()

        self.pathEdit.setPlaceholderText(
            "Select save directory..."
        )

        if os.path.isdir(config.DEFAULT_SAVE_DIR):

            self.pathEdit.setText(
                config.DEFAULT_SAVE_DIR
            )

        # =====================================
        # Buttons
        # =====================================

        self.btnInit = QPushButton("Initialize")
        self.btnPreview = QPushButton("Preview")
        self.btnBackground = QPushButton("Capture Background")
        self.btnROI1 = QPushButton("Draw ROI1")
        self.btnROI2 = QPushButton("Draw ROI2")
        self.btnSaveROI = QPushButton("Save ROI")
        self.btnLoadROI = QPushButton("Load ROI")
        self.btnBrowse = QPushButton("Browse")
        self.btnTestReward = QPushButton("Test Reward")
        self.btnCalibrate = QPushButton("Calibrate Valve")
        self.btnFlush = QPushButton("Start Flush")
        self.btnFlush.setCheckable(True)
        self.btnTestIR = QPushButton("Test IR Sensors")
        self.btnOffline = QPushButton("Track Offline")
        self.btnStart = QPushButton("Start Experiment")
        self.btnStop = QPushButton("Stop Experiment")

        # =====================================
        # Layouts
        # =====================================

        videoLayout = QHBoxLayout()
        videoLayout.addWidget(self.videoWidget, 1)
        videoLayout.addWidget(self.thresholdWidget, 1)

        statusLayout = QHBoxLayout()
        statusLayout.addWidget(self.statusLabel)
        statusLayout.addStretch()
        statusLayout.addWidget(self.fpsLabel)
        statusLayout.addSpacing(20)
        statusLayout.addWidget(self.trialLabel)
        statusLayout.addSpacing(20)
        statusLayout.addWidget(self.rewardLabel)

        acquisitionLayout = QHBoxLayout()
        acquisitionLayout.addWidget(self.btnInit)
        acquisitionLayout.addWidget(self.btnPreview)
        acquisitionLayout.addWidget(self.btnBackground)
        acquisitionLayout.addStretch()

        roiLayout = QHBoxLayout()
        roiLayout.addWidget(self.btnROI1)
        roiLayout.addWidget(self.btnROI2)
        roiLayout.addWidget(self.btnSaveROI)
        roiLayout.addWidget(self.btnLoadROI)
        roiLayout.addWidget(self.btnTestReward)
        roiLayout.addWidget(self.btnCalibrate)
        roiLayout.addWidget(self.btnFlush)
        roiLayout.addWidget(self.btnTestIR)
        roiLayout.addWidget(self.btnOffline)
        roiLayout.addStretch()

        # Session type: exactly one is ticked (tracking is always recorded)
        self.sessionGroup = QButtonGroup(self)
        self.sessionGroup.setExclusive(True)

        self.sessionChecks = {}

        for key, label in session_files.SESSION_TYPES:

            check = QCheckBox(label)

            self.sessionGroup.addButton(check)

            self.sessionChecks[key] = check

        self.sessionChecks["tracking"].setToolTip(
            "Video and tracking only. No TTLs are sent."
        )

        self.sessionChecks["photometry"].setToolTip(
            "Also send a sync TTL to the TDT RZ10 when the experiment "
            "starts (Bpod BNC %d)." % config.SYNC_BNC
        )

        self.sessionChecks["opto"].setToolTip(
            "Also send opto TTL triggers (Bpod BNC %d) when the mouse is "
            "in the ROI chosen below." % config.OPTO_BNC
        )

        self.sessionChecks["photometry_opto"].setToolTip(
            "Sync TTL to the TDT at the start and opto TTL triggers."
        )

        self.sessionChecks[
            session_files.valid_session_type(
                getattr(config, "SESSION_TYPE", "tracking")
            )
        ].setChecked(True)

        sessionLayout = QHBoxLayout()
        sessionLayout.addWidget(QLabel("Session type:"))

        for check in self.sessionChecks.values():
            sessionLayout.addWidget(check)

        sessionLayout.addStretch()

        # Opto TTL (Bpod BNC) triggers; both can be on, none = no opto TTL
        self.chkOptoGreen = QCheckBox("Green ROI")
        self.chkOptoRed = QCheckBox("Red ROI")

        self.chkOptoGreen.setChecked(config.OPTO_TRIGGER_GREEN)
        self.chkOptoRed.setChecked(config.OPTO_TRIGGER_RED)

        self.chkOptoGreen.setToolTip(
            "Send the opto TTL when the mouse enters the green ROI "
            "while the task is armed (one per trial)."
        )

        self.chkOptoRed.setToolTip(
            "Send the opto TTL when the mouse is in the red ROI after "
            "the trial has ended (the IR beam break that follows a "
            "reward). One per trial."
        )

        experimentLayout = QHBoxLayout()
        experimentLayout.addWidget(self.btnStart)
        experimentLayout.addWidget(self.btnStop)
        experimentLayout.addSpacing(30)
        experimentLayout.addWidget(QLabel("Opto TTL starts in:"))
        experimentLayout.addWidget(self.chkOptoGreen)
        experimentLayout.addWidget(self.chkOptoRed)
        experimentLayout.addStretch()

        saveLayout = QHBoxLayout()
        saveLayout.addWidget(QLabel("Mouse ID:"))
        saveLayout.addWidget(self.mouseEdit)
        saveLayout.addWidget(QLabel("Save Directory:"))
        saveLayout.addWidget(self.pathEdit)
        saveLayout.addWidget(self.btnBrowse)

        mainLayout = QVBoxLayout()
        # Video takes all spare space; the controls keep their height
        mainLayout.addLayout(videoLayout, 1)
        mainLayout.addLayout(statusLayout)
        mainLayout.addLayout(acquisitionLayout)
        mainLayout.addLayout(roiLayout)
        mainLayout.addLayout(sessionLayout)
        mainLayout.addLayout(experimentLayout)

        self.settingsPanel = SettingsPanel({
            "EXPOSURE_US": self.EXPOSURE_US,
            "GAIN": self.GAIN,
            "CAMERA_FPS": self.CAMERA_FPS,
            "THRESHOLD": self.THRESHOLD,
            "MIN_CONTOUR_AREA": self.MIN_CONTOUR_AREA,
            "MAX_CONTOUR_AREA": self.MAX_CONTOUR_AREA,
            "DETECTION_SCALE": self.DETECTION_SCALE,
            "BRIGHTNESS_COMP": self.BRIGHTNESS_COMP,
            "MORPH_KERNEL_SIZE": self.MORPH_KERNEL_SIZE,
            "BODY_OPEN_SIZE": self.BODY_OPEN_SIZE,
            "TRACK_POLARITY": self.TRACK_POLARITY,
            "TRACK_LOST_GRACE_S": self.TRACK_LOST_GRACE_S,
            "DWELL_TIME_S": self.DWELL_TIME,
            "REWARD_LOCKOUT_S": self.REWARD_LOCKOUT,
            "TOTAL_TRIALS": self.TOTAL_TRIALS,
            "MAX_SESSION_HOURS": self.MAX_SESSION_HOURS,
            "VALVE_OPEN_MS": self.VALVE_OPEN_MS,
            "OPTO_TTL_MS": self.OPTO_TTL_MS,
            "CALIBRATE_PULSES": self.CALIBRATE_PULSES,
            "NUM_BACKGROUND_FRAMES": self.NUM_BACKGROUND_FRAMES
        })

        self.settingsPanel.changed.connect(self.on_setting_changed)

        self.settingsPanel.save_requested.connect(self.save_defaults)

        mainLayout.addWidget(self.settingsPanel)

        mainLayout.addLayout(saveLayout)

        central = QWidget()

        central.setLayout(
            mainLayout
        )

        self.setCentralWidget(
            central
        )

        #
        # Fit the window to the screen
        #
        screen = QApplication.primaryScreen().availableGeometry()

        self.resize(
            int(screen.width() * config.WINDOW_SCREEN_FRACTION),
            int(screen.height() * config.WINDOW_SCREEN_FRACTION)
        )

        # =====================================
        # Connections
        # =====================================

        self.videoWidget.roi_created.connect(self.roi_created)
        self.thresholdWidget.roi_created.connect(self.roi_created)

        self.btnInit.clicked.connect(self.initialize)
        self.btnPreview.clicked.connect(self.preview)
        self.btnBackground.clicked.connect(self.capture_background)
        self.btnROI1.clicked.connect(self.draw_roi1)
        self.btnROI2.clicked.connect(self.draw_roi2)
        self.btnSaveROI.clicked.connect(self.save_rois)
        self.btnLoadROI.clicked.connect(self.load_rois)
        self.btnBrowse.clicked.connect(self.select_save_path)
        self.btnTestReward.clicked.connect(lambda: self.reward())
        self.btnCalibrate.clicked.connect(self.calibrate_valve)
        self.btnFlush.clicked.connect(self.toggle_flush)
        self.btnTestIR.clicked.connect(self.test_ir_sensors)
        self.btnOffline.clicked.connect(self.track_offline)

        self.valve_event.connect(self.on_valve_event)

        self.chkOptoGreen.toggled.connect(self.on_opto_setting_changed)
        self.chkOptoRed.toggled.connect(self.on_opto_setting_changed)

        self.sessionGroup.buttonToggled.connect(
            lambda *_: self.apply_session_type()
        )

        self.apply_session_type()
        self.btnStart.clicked.connect(self.start_tracking)
        self.btnStop.clicked.connect(self.stop_tracking)

    # =====================================================
    # HELPERS
    # =====================================================

    def tracking_active(self):

        return self.tracker is not None

    def now_string(self):

        return datetime.datetime.now().strftime(
            config.LOG_TIMESTAMP_FORMAT
        )

    # =====================================================
    # LIVE SETTINGS
    #
    # Values are stored on the window (used for the next
    # Initialize / Start) and pushed to any live object.
    # =====================================================

    def on_setting_changed(self, key, value):

        applied = value

        try:

            if key == "EXPOSURE_US":

                if self.camera:
                    applied = self.camera.set_exposure(value)

                self.EXPOSURE_US = applied

            elif key == "GAIN":

                if self.camera:
                    applied = self.camera.set_gain(value)

                self.GAIN = applied

            elif key == "CAMERA_FPS":

                if self.camera:
                    self.camera.set_fps(value)

                self.CAMERA_FPS = value

            elif key == "THRESHOLD":

                self.THRESHOLD = value

                if self.tracker:
                    self.tracker.threshold = value

            elif key == "MIN_CONTOUR_AREA":

                self.MIN_CONTOUR_AREA = value

                if self.tracker:
                    self.tracker.min_contour_area = value

            elif key == "MAX_CONTOUR_AREA":

                self.MAX_CONTOUR_AREA = value

                if self.tracker:
                    self.tracker.max_contour_area = value

            elif key == "DETECTION_SCALE":

                self.DETECTION_SCALE = value

                if self.tracker:
                    self.tracker.set_detection_scale(value)

            elif key == "BRIGHTNESS_COMP":

                self.BRIGHTNESS_COMP = value

                if self.tracker:
                    self.tracker.brightness_comp = value

            elif key == "MORPH_KERNEL_SIZE":

                #
                # Kernels must be odd
                #
                applied = max(1, int(value)) | 1

                self.MORPH_KERNEL_SIZE = applied

                if self.tracker:
                    self.tracker.set_kernel_size(applied)

            elif key == "BODY_OPEN_SIZE":

                self.BODY_OPEN_SIZE = value

                if self.tracker:
                    self.tracker.set_body_open_size(value)

            elif key == "TRACK_POLARITY":

                self.TRACK_POLARITY = value

                if self.tracker:
                    self.tracker.polarity = value

            elif key == "TRACK_LOST_GRACE_S":

                self.TRACK_LOST_GRACE_S = value

                if self.tracker:
                    self.tracker.lost_grace = value

            elif key == "DWELL_TIME_S":

                self.DWELL_TIME = value

                if self.tracker:
                    self.tracker.dwell_time = value

            elif key == "REWARD_LOCKOUT_S":

                self.REWARD_LOCKOUT = value

                if self.tracker:
                    self.tracker.lockout = value

            elif key == "TOTAL_TRIALS":

                self.TOTAL_TRIALS = value

                self.update_trial_label()

                self.check_trial_limit()

            elif key == "MAX_SESSION_HOURS":

                self.MAX_SESSION_HOURS = value

            elif key == "VALVE_OPEN_MS":

                self.VALVE_OPEN_MS = value

                if self.valve:
                    self.valve.open_ms = value

            elif key == "OPTO_TTL_MS":

                self.OPTO_TTL_MS = value

            elif key == "CALIBRATE_PULSES":

                self.CALIBRATE_PULSES = value

            elif key == "NUM_BACKGROUND_FRAMES":

                self.NUM_BACKGROUND_FRAMES = value

        except Exception as e:

            self.statusLabel.setText(
                f"Could not apply {key}: {e}"
            )

            return

        #
        # Show the value that was really applied (e.g. clamped)
        #
        if applied != value:

            self.settingsPanel.set_value(
                key,
                applied
            )

        self.log_event(
            "SettingChanged",
            f"{key}={applied}"
        )

    def save_defaults(self):

        config_path = os.path.join(
            config.PROJECT_DIR,
            "config.py"
        )

        answer = QMessageBox.question(
            self,
            "Save as defaults",
            f"Overwrite the live-settings values in:\n{config_path}\n\n"
            "This replaces the current defaults.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )

        if answer != QMessageBox.Yes:
            return

        try:

            update_config_file(
                config_path,
                self.settingsPanel.values()
            )

        except (OSError, KeyError) as e:

            QMessageBox.critical(
                self,
                "Save as defaults",
                f"Could not update config.py:\n{e}"
            )

            return

        self.statusLabel.setText(
            "Defaults saved to config.py"
        )

        self.log_event(
            "DefaultsSaved",
            str(self.settingsPanel.values())
        )

    # =====================================================
    # INITIALIZATION
    # =====================================================

    def initialize(self):
        """
        Connects the camera and the Bpod. Either is optional (handy for
        debugging): with only one connected its own controls work, but
        Start Experiment stays blocked until both are present. Pressing
        Initialize again retries whatever is still missing.
        """

        if self.camera is not None and self.valve is not None:

            QMessageBox.information(
                self,
                "Initialize",
                "Hardware is already initialized."
            )

            return

        camera_error = None

        if self.camera is None:

            try:

                camera = SpinnakerCamera()

                camera.initialize(
                    fps=self.CAMERA_FPS,
                    exposure_us=self.EXPOSURE_US,
                    gain=self.GAIN
                )

                self.camera = camera

            except Exception as e:

                camera_error = str(e)

                try:

                    camera.close()

                except Exception:
                    pass

                self.camera = None

        bpod_error = None

        if self.valve is None:

            try:

                self.valve = BpodValve(
                    port=self.BPOD_PORT,
                    valve=self.BPOD_VALVE,
                    open_ms=self.VALVE_OPEN_MS,
                    callback=self.valve_event.emit
                )

                print(
                    self.valve.describe()
                )

            except Exception as e:

                bpod_error = str(e)

                self.valve = None

        #
        # The camera may not reach the requested rate
        #
        if self.camera is not None and self.camera.fps:

            self.settingsPanel.set_value(
                "CAMERA_FPS",
                int(round(self.camera.fps))
            )

        if self.camera is not None and self.valve is not None:

            self.statusLabel.setText(
                "Camera + Bpod Connected"
            )

            return

        missing = []

        if self.camera is None:

            missing.append(f"Camera: {camera_error}")

        if self.valve is None:

            missing.append(f"Bpod: {bpod_error}")

        if self.camera is None and self.valve is None:

            self.statusLabel.setText(
                "Nothing connected - experiment disabled"
            )

            QMessageBox.critical(
                self,
                "Initialization Error",
                "\n\n".join(missing)
            )

            return

        if self.camera is None:

            self.statusLabel.setText(
                "Bpod connected, NO CAMERA - experiment disabled"
            )

            usable = (
                "Valve and IR sensor tests work. Preview, background "
                "capture and experiments need the camera."
            )

        else:

            self.statusLabel.setText(
                "Camera connected, NO BPOD - experiment disabled"
            )

            usable = (
                "Preview, background capture and ROI drawing work. "
                "Valve / IR tests and experiments need the Bpod."
            )

        QMessageBox.warning(
            self,
            "Partial initialization",
            "\n\n".join(missing)
            + "\n\n"
            + usable
            + "\nPress Initialize again once it is connected."
        )

    # =====================================================
    # PREVIEW
    # =====================================================

    def preview(self):

        if self.camera is None:

            QMessageBox.warning(
                self,
                "Warning",
                "Initialize Camera First"
            )

            return

        if self.tracking_active():

            QMessageBox.warning(
                self,
                "Warning",
                "Stop the experiment before using Preview."
            )

            return

        #
        # Toggle preview
        #

        if not self.preview_running:

            self.preview_thread = PreviewThread(
                self.camera
            )

            self.preview_thread.frame_ready.connect(
                self.show_frame
            )

            self.preview_thread.error.connect(
                self.preview_failed
            )

            self.preview_thread.start()

            self.preview_running = True

            self.btnPreview.setText(
                "Stop Preview"
            )

            self.statusLabel.setText(
                "Live Preview Running"
            )

        else:

            self.stop_preview()

    def preview_failed(self, message):

        self.stop_preview()

        QMessageBox.critical(
            self,
            "Preview Error",
            message
        )

    # =====================================================
    # STOP PREVIEW
    # =====================================================

    def stop_preview(self):

        if self.preview_thread:

            self.preview_thread.stop()

            self.preview_thread.wait()

            self.preview_thread = None

        self.preview_running = False

        self.btnPreview.setText(
            "Preview"
        )

        self.statusLabel.setText(
            "Preview Stopped"
        )

    # =====================================================
    # BACKGROUND
    # =====================================================

    def capture_background(self):

        if self.camera is None:

            QMessageBox.warning(
                self,
                "Warning",
                "Initialize camera first."
            )
            return

        if self.tracking_active():

            QMessageBox.warning(
                self,
                "Warning",
                "Stop the experiment before capturing a new background."
            )
            return

        #
        # If preview is running, stop it first
        #
        if self.preview_running:

            self.stop_preview()

        self.statusLabel.setText(
            "Capturing Background..."
        )

        QApplication.processEvents()

        try:

            num_frames = self.NUM_BACKGROUND_FRAMES

            frames = []

            attempts = 0

            #
            # get_frame() returns None on timeout / incomplete image
            #
            while (
                len(frames) < num_frames
                and
                attempts < num_frames * 5
            ):

                attempts += 1

                frame = self.camera.get_frame()

                if frame is None:
                    continue

                if frame.ndim == 3:

                    gray = cv2.cvtColor(
                        frame,
                        cv2.COLOR_BGR2GRAY
                    )

                else:

                    gray = frame

                frames.append(
                    gray.astype(np.float32)
                )

            if len(frames) < num_frames:

                raise RuntimeError(
                    f"Only {len(frames)} of {num_frames} "
                    "frames could be acquired."
                )

            #
            # Average frames
            #
            self.background = np.mean(
                frames,
                axis=0
            ).astype(
                np.uint8
            )

            self.statusLabel.setText(
                f"Background Captured ({num_frames} frames)"
            )

            QMessageBox.information(
                self,
                "Background",
                "Background captured successfully."
            )

        except Exception as e:

            self.statusLabel.setText(
                "Background capture failed"
            )

            QMessageBox.critical(
                self,
                "Background Capture Error",
                str(e)
            )

    # =====================================================
    # ROI DRAWING
    # =====================================================

    def draw_roi1(self):

        self.statusLabel.setText(
            "Draw ROI1"
        )

        self.videoWidget.set_mode("ROI1")
        self.thresholdWidget.set_mode("ROI1")

    def draw_roi2(self):

        self.statusLabel.setText(
            "Draw ROI2"
        )

        self.videoWidget.set_mode("ROI2")
        self.thresholdWidget.set_mode("ROI2")

    def apply_roi(self, roi_name, roi):
        """
        Single place where an ROI is pushed to every consumer.
        """

        if roi_name == "ROI1":

            self.roi1 = roi

            self.videoWidget.roi1 = roi
            self.thresholdWidget.roi1 = roi

            if self.tracker:

                self.tracker.roi1 = roi

        elif roi_name == "ROI2":

            self.roi2 = roi

            self.videoWidget.roi2 = roi
            self.thresholdWidget.roi2 = roi

            if self.tracker:

                self.tracker.roi2 = roi

        self.videoWidget.update()

        self.thresholdWidget.update()

    def roi_created(
        self,
        roi,
        roi_name
    ):

        self.apply_roi(
            roi_name,
            roi
        )

        self.log_roi_update(
            roi_name,
            roi
        )

        self.save_rois()

        frame_number = 0

        if self.tracker is not None:

            frame_number = (
                self.tracker.frame_number
            )

        self.log_event(
            f"{roi_name}_UPDATED",
            (
                f"Frame={frame_number}, "
                f"ROI={roi}"
            )
        )

    # =====================================================
    # TRACKING
    # =====================================================

    def write_csv_header(self, path, header):

        with open(
            path,
            "w",
            newline=""
        ) as f:

            csv.writer(f).writerow(
                header
            )

    def start_tracking(self):

        if self.tracking_active():

            QMessageBox.information(
                self,
                "Experiment",
                "Experiment is already running."
            )

            return

        if self.preview_running:
            self.stop_preview()

        if self.camera is None or self.valve is None:

            QMessageBox.warning(
                self,
                "Warning",
                "Cannot start: the camera is not connected. "
                "Initialize with both camera and Bpod first."
                if self.camera is None else
                "Cannot start: Bpod is not connected. Initialize first."
            )

            return

        if self.background is None:

            QMessageBox.warning(
                self,
                "Warning",
                "Capture background first."
            )

            return

        #
        # The TTL outputs this session type needs must exist on the Bpod
        #
        session_type = self.session_type()

        ttl_missing = (
            session_files.uses_photometry(session_type)
            and self.valve.sync_channel is None
        ) or (
            session_files.uses_opto(session_type)
            and self.valve.opto_channel is None
        )

        if ttl_missing:

            QMessageBox.warning(
                self,
                "Session type",
                "This session type needs a TTL output the Bpod does not "
                f"have:\n{self.valve.ttl_problem}"
            )

            return

        #
        # Save directory
        #
        save_root = self.pathEdit.text().strip()

        if not save_root:

            QMessageBox.warning(
                self,
                "Save Directory",
                "Please select a save directory."
            )

            return

        if not os.path.isdir(save_root):

            QMessageBox.warning(
                self,
                "Invalid Save Directory",
                f"Folder does not exist:\n{save_root}"
            )

            return

        mouse_id = self.mouseEdit.text().strip()

        problem = session_files.invalid_mouse_id(mouse_id)

        if problem:

            QMessageBox.warning(
                self,
                "Mouse ID",
                problem
            )

            self.mouseEdit.setFocus()

            return

        #
        # Grab a frame to size the video (retry on timeouts)
        #
        frame = None

        for _ in range(50):

            frame = self.camera.get_frame()

            if frame is not None:
                break

        if frame is None:

            QMessageBox.critical(
                self,
                "Camera",
                "Could not acquire a frame from the camera."
            )

            return

        h, w = frame.shape[:2]

        #
        # Create session folder
        #
        started = datetime.datetime.now()

        self.session_stamp = started.strftime(
            config.SESSION_TIMESTAMP_FORMAT
        )

        #
        # <save dir> / <mouse ID> / <date>; the files inside carry the
        # session start time, so several sessions a day can share it
        #
        self.session_folder = os.path.join(
            save_root,
            mouse_id,
            started.strftime(
                getattr(config, "DATE_FOLDER_FORMAT", "%Y%m%d")
            )
        )

        os.makedirs(
            self.session_folder,
            exist_ok=True
        )

        print(
            "Session Folder:",
            self.session_folder
        )

        cv2.imwrite(
            os.path.join(
                self.session_folder,
                session_files.stamped(
                    config.BACKGROUND_FILENAME,
                    self.session_stamp
                )
            ),
            self.background
        )

        #
        # Video writer (use the real camera rate)
        #
        video_fps = self.camera.fps or self.CAMERA_FPS

        self.video_writer = FFmpegWriter(
            os.path.join(
                self.session_folder,
                session_files.stamped(
                    config.VIDEO_FILENAME,
                    self.session_stamp
                )
            ),
            video_fps,
            w,
            h,
            frame.ndim == 3
        )

        if not self.video_writer.isOpened():

            error = self.video_writer.error

            self.video_writer = None

            QMessageBox.critical(
                self,
                "Video",
                "Could not open the video file for writing.\n"
                f"{error or ''}"
            )

            return

        print(
            "Video encoder:",
            self.video_writer.encoder
        )

        #
        # Session files
        #
        self.events_file = os.path.join(
            self.session_folder,
            session_files.stamped(
                config.EVENTS_FILENAME,
                self.session_stamp
            )
        )

        self.write_csv_header(
            self.events_file,
            ["Timestamp", "Event", "Details"]
        )

        self.roi_file = os.path.join(
            self.session_folder,
            session_files.stamped(
                config.ROI_HISTORY_FILENAME,
                self.session_stamp
            )
        )

        self.write_csv_header(
            self.roi_file,
            [
                "Timestamp",
                "Frame",
                "ROI",
                "X",
                "Y",
                "Width",
                "Height",
                "RewardState"
            ]
        )

        self.tracking_file = os.path.join(
            self.session_folder,
            session_files.stamped(
                config.TRACKING_FILENAME,
                self.session_stamp
            )
        )

        self.tracking_fh = open(
            self.tracking_file,
            "w",
            newline=""
        )

        self.tracking_writer = csv.writer(
            self.tracking_fh
        )

        self.tracking_writer.writerow(
            [
                "Frame",
                "Timestamp",
                "Tracked",
                "X",
                "Y",
                "RewardArmed",
                "InsideROI1",
                "InsideROI2",
                "RewardState"
            ]
        )

        self.tracking_rows = 0

        #
        # Recorder
        #
        self.recorder = RecorderThread(
            self.video_writer
        )

        self.recorder.start()

        #
        # Tracker
        #
        self.tracker = TrackingThread(
            self.camera,
            threshold=self.THRESHOLD,
            min_contour_area=self.MIN_CONTOUR_AREA,
            max_contour_area=self.MAX_CONTOUR_AREA,
            dwell_time=self.DWELL_TIME,
            lockout=self.REWARD_LOCKOUT,
            polarity=self.TRACK_POLARITY,
            kernel_size=self.MORPH_KERNEL_SIZE,
            body_open_size=self.BODY_OPEN_SIZE,
            lost_grace=self.TRACK_LOST_GRACE_S,
            detection_scale=self.DETECTION_SCALE,
            brightness_comp=self.BRIGHTNESS_COMP
        )

        self.tracker.recorder = self.recorder

        self.tracker.background = self.background

        self.tracker.roi1 = self.roi1

        self.tracker.roi2 = self.roi2

        self.tracker.opto_green, self.tracker.opto_red = self.opto_flags()

        self.tracker.opto_signal.connect(self.on_tracker_opto)

        self.tracker.frame_ready.connect(self.show_frame)

        self.tracker.threshold_ready.connect(self.show_threshold)

        self.tracker.reward_signal.connect(self.on_tracker_reward)

        self.tracker.tracking_data.connect(self.log_tracking)

        self.tracker.log_event.connect(self.log_event)

        self.tracker.fps_ready.connect(self.update_fps)

        #
        # Record the ROIs in effect at the start of the session so
        # roi_history.csv is a complete record (later edits are appended)
        #
        for roi_name, roi in (
            ("ROI1", self.roi1),
            ("ROI2", self.roi2)
        ):

            if roi:

                self.log_roi_update(
                    roi_name,
                    roi
                )

        #
        # Log experiment start, then start tracking
        #
        self.log_event(
            "ExperimentStart",
            f"total_trials={self.TOTAL_TRIALS}, "
            f"max_hours={self.MAX_SESSION_HOURS}"
        )

        self.log_event(
            "VideoEncoder",
            f"{self.video_writer.encoder}, "
            f"quality={config.VIDEO_QUALITY}"
        )

        self.log_event(
            "SessionType",
            session_type
        )

        if session_files.uses_opto(session_type):

            self.log_event(
                "OptoSettings",
                f"green={self.chkOptoGreen.isChecked()}, "
                f"red={self.chkOptoRed.isChecked()}, "
                f"bnc={config.OPTO_BNC}, width_ms={self.OPTO_TTL_MS}"
            )

        self.trials_done = 0

        self.last_trial = False

        self.stop_reason = ""

        self.update_trial_label()

        self.session_timer.start(
            int(self.MAX_SESSION_HOURS * 3600 * 1000)
        )

        self.tracker.start()

        # Fiber photometry sessions: TTL to the TDT RZ10 marking the start
        if session_files.uses_photometry(session_type):
            self.send_sync_ttl()

        # The session type is fixed while the experiment runs
        self.set_session_type_enabled(False)

        #
        # The video file is written at a fixed rate; the time limit
        # is armed at start
        #
        self.settingsPanel.set_enabled(
            "MAX_SESSION_HOURS",
            False
        )

        self.settingsPanel.set_enabled(
            "CAMERA_FPS",
            False
        )

        self.settingsPanel.set_enabled(
            "NUM_BACKGROUND_FRAMES",
            False
        )

        self.statusLabel.setText(
            "Tracking Running"
        )

    def stop_tracking(self):

        if self.tracker is None:
            return

        self.session_timer.stop()

        self.tracker.stop()

        self.tracker.wait()

        #
        # Deliver signals still queued from the tracker thread
        # while the files are open
        #
        QApplication.processEvents()

        #
        # The video header says CAMERA fps; report what was really
        # achieved so a slow tracking loop is not silent
        #
        achieved = self.tracker.measured_fps

        nominal = (
            self.camera.fps or self.CAMERA_FPS
            if self.camera else self.CAMERA_FPS
        )

        dropped = self.recorder.dropped if self.recorder else 0

        slow = achieved < 0.95 * nominal

        self.log_event(
            "RecordingRate",
            f"achieved={achieved:.1f} fps, nominal={nominal:.1f} fps, "
            f"frames={self.tracker.frame_number}, "
            f"video_frames_dropped={dropped}"
        )

        self.log_event(
            "ExperimentStop"
        )

        self.tracker = None

        self.set_session_type_enabled(True)

        #
        # Drains the queue, then releases the video writer
        #
        if self.recorder:

            self.recorder.stop()

            self.recorder = None

        if self.video_writer is not None and self.video_writer.error:

            self.log_event(
                "VideoError",
                self.video_writer.error
            )

            QMessageBox.warning(
                self,
                "Video",
                self.video_writer.error
            )

        self.video_writer = None

        if self.tracking_fh is not None:

            self.tracking_fh.close()

            self.tracking_fh = None

            self.tracking_writer = None

        self.events_file = None
        self.roi_file = None
        self.tracking_file = None

        self.settingsPanel.set_enabled(
            "CAMERA_FPS",
            True
        )

        self.settingsPanel.set_enabled(
            "NUM_BACKGROUND_FRAMES",
            True
        )

        self.settingsPanel.set_enabled(
            "MAX_SESSION_HOURS",
            True
        )

        if slow:

            self.statusLabel.setText(
                f"Tracking Stopped - WARNING: only {achieved:.0f} fps "
                f"processed (camera {nominal:.0f}); video plays too fast. "
                "Lower Detect scale."
            )

        elif dropped:

            self.statusLabel.setText(
                f"Tracking Stopped - WARNING: {dropped} video frames "
                "were dropped (disk/encoder too slow); tracking.csv is complete."
            )

        else:

            self.statusLabel.setText(
                f"Tracking Stopped - {self.stop_reason}"
                if self.stop_reason else
                "Tracking Stopped"
            )

    # =====================================================
    # SESSION LIMITS (total trials / maximum duration)
    # =====================================================

    def update_trial_label(self):

        self.trialLabel.setText(
            f"Trials: {self.trials_done} / {self.TOTAL_TRIALS}"
        )

    def on_tracker_reward(self):
        """
        Reward earned by the animal (not the Test Reward button). Each
        reward is one trial toward TOTAL_TRIALS.
        """

        if not self.reward():
            return

        self.trials_done += 1

        self.update_trial_label()

        self.check_trial_limit()

    def check_trial_limit(self):
        """
        The total number of rewards is reached (or TOTAL_TRIALS was
        lowered to what has been earned). The trial in progress ends at
        its IR beam break at the reward port, so wait for that break;
        if no trial is in progress, stop now.
        """

        if self.tracker is None or self.trials_done < self.TOTAL_TRIALS:
            return

        if self.tracker.reward_state == config.STATE_WAIT_IR_BREAK:

            self.last_trial = True

        else:

            self.finish_trials()

    def finish_trials(self):

        if self.stop_reason:
            return

        self.stop_reason = (
            f"all {self.trials_done} trials (rewards) completed"
        )

        self.log_event(
            "TrialLimitReached",
            f"{self.trials_done} of {self.TOTAL_TRIALS}"
        )

        # Let the current event handler finish before shutting down
        QTimer.singleShot(0, self.stop_tracking)

    def on_time_limit(self):

        if self.tracker is None or self.stop_reason:
            return

        self.stop_reason = (
            f"{self.MAX_SESSION_HOURS:g} h time limit reached "
            f"({self.trials_done} trials completed)"
        )

        self.log_event(
            "TimeLimitReached",
            f"{self.MAX_SESSION_HOURS:g} h, "
            f"{self.trials_done} trials completed"
        )

        self.stop_tracking()

    # =====================================================
    # TTL OUTPUTS (TDT sync, opto trigger)
    # =====================================================

    def send_sync_ttl(self):
        """
        One pulse on the sync BNC at the experiment start. The Bpod
        reports when it actually went high (SyncTTL event).
        """

        if self.valve is None:

            self.log_event(
                "SyncTTLNotSent",
                "Bpod not connected"
            )

            self.statusLabel.setText(
                "Sync TTL not sent: Bpod not connected"
            )

            return

        if not self.valve.ttl_pulse("sync", config.SYNC_TTL_MS):

            self.statusLabel.setText(
                f"Sync TTL not sent: {self.valve.ttl_problem}"
            )

    def on_tracker_opto(self, roi):

        if self.valve is None:

            self.log_event(
                "OptoTTLNotSent",
                f"ROI={roi}, Bpod not connected"
            )

            return

        self.valve.ttl_pulse("opto", self.OPTO_TTL_MS)

    def session_type(self):

        for key, check in self.sessionChecks.items():

            if check.isChecked():
                return key

        return session_files.DEFAULT_SESSION_TYPE

    def opto_flags(self):
        """
        (green, red) opto triggers in effect: the ROI boxes only count in
        an optostim session.
        """

        if not session_files.uses_opto(self.session_type()):
            return False, False

        return (
            self.chkOptoGreen.isChecked(),
            self.chkOptoRed.isChecked()
        )

    def apply_session_type(self):
        """
        The opto ROI boxes only make sense in an optostim session.
        """

        opto = session_files.uses_opto(self.session_type())

        self.chkOptoGreen.setEnabled(opto)
        self.chkOptoRed.setEnabled(opto)

    def set_session_type_enabled(self, enabled):

        for check in self.sessionChecks.values():
            check.setEnabled(enabled)

    def on_opto_setting_changed(self):

        if self.tracker is not None:

            green, red = self.opto_flags()

            self.tracker.opto_green = green
            self.tracker.opto_red = red

            if session_files.uses_opto(self.session_type()):

                self.log_event(
                    "OptoSettings",
                    f"green={green}, red={red}, "
                    f"bnc={config.OPTO_BNC}, width_ms={self.OPTO_TTL_MS}"
                )

    # =====================================================
    # REWARD
    # =====================================================

    def reward(self):

        if self.valve is None:

            self.statusLabel.setText(
                "Reward not sent: Bpod not connected"
            )

            return False

        if not self.valve.pulse():
            return False

        self.rewards += 1

        self.log_event(
            "RewardDelivered",
            f"Reward #{self.rewards}"
        )

        self.rewardLabel.setText(
            f"Rewards: {self.rewards}"
        )

        print(
            f"Reward #{self.rewards}"
        )

        return True

    def calibrate_valve(self):

        if self.valve is None:

            self.statusLabel.setText(
                "Calibrate not started: Bpod not connected"
            )

            return

        if not self.valve.calibrate(
            n_pulses=self.CALIBRATE_PULSES,
            duration_ms=self.VALVE_OPEN_MS
        ):

            self.statusLabel.setText(
                "Valve is busy"
            )

            return

        self.btnCalibrate.setEnabled(False)

        self.btnTestReward.setEnabled(False)

        self.btnFlush.setEnabled(False)

        self.statusLabel.setText(
            f"Calibrating valve: {self.CALIBRATE_PULSES} x "
            f"{self.VALVE_OPEN_MS} ms"
        )

        self.log_event(
            "ValveCalibrationStarted",
            f"pulses={self.CALIBRATE_PULSES}, "
            f"open_ms={self.VALVE_OPEN_MS}"
        )

    def toggle_flush(self, checked):

        if checked:

            if self.valve is None or not self.valve.start_flush():

                self.btnFlush.setChecked(False)

                self.statusLabel.setText(
                    "Flush not started: Bpod not connected or valve busy"
                )

                return

            self.btnFlush.setText("Stop Flush")

            self.btnCalibrate.setEnabled(False)

            self.btnTestReward.setEnabled(False)

            self.statusLabel.setText("Flushing valve (open)")

            self.log_event("ValveFlushStarted", "")

        elif self.valve is not None:

            self.valve.stop_flush()

    def test_ir_sensors(self):

        if self.valve is None:

            self.statusLabel.setText(
                "Test IR Sensors: Bpod not connected (Initialize first)"
            )

            return

        if self.ir_dialog is None:

            self.ir_dialog = IRTestDialog(self.valve, self)

            self.ir_dialog.finished.connect(self.ir_dialog_closed)

            self.ir_dialog.resize(700, 340)

        self.ir_dialog.show()

        self.ir_dialog.raise_()

    def ir_dialog_closed(self):

        self.ir_dialog = None

    def on_valve_event(self, event, details):

        if self.ir_dialog is not None:

            self.ir_dialog.on_valve_event(event, details)

        trial_done = False

        if event in ("IRBroken", "IRCleared"):

            # Frame number ties the beam event to the video
            if self.tracker is not None:

                details = (
                    f"Frame={self.tracker.frame_number}, {details}"
                )

                before = self.tracker.reward_state

                self.tracker.on_ir_event(event == "IRBroken")

                # A trial ends at the first IR break after the reward
                trial_done = (
                    before == config.STATE_WAIT_IR_BREAK
                    and
                    self.tracker.reward_state
                    == config.STATE_WAIT_IR_CLEAR
                )

        if event in ("SyncTTL", "OptoTTL") and self.tracker is not None:

            # Tie the pulse to the video: VideoTime is in the clock of the
            # Timestamp column of tracking.csv
            m = re.search(r"wall=([0-9.]+)", details)

            if m:

                details += (
                    f", VideoTime="
                    f"{float(m.group(1)) - self.tracker.start_time:.4f}"
                    f", Frame={self.tracker.frame_number}"
                )

        if event == "TTLError":

            self.statusLabel.setText(f"TTL not sent: {details}")

        if event == "IRMonitorError":

            self.statusLabel.setText(f"IR monitor stopped: {details}")

        self.log_event(
            event,
            details
        )

        # The trial of the last reward ends at its IR beam break
        if trial_done and self.last_trial:

            self.finish_trials()

        if event in ("ValveCalibrated", "ValveFlushEnded", "ValveError"):

            # Calibration / flush is over (or failed): restore the buttons
            self.btnFlush.setChecked(False)

            self.btnFlush.setText("Start Flush")

            self.btnFlush.setEnabled(True)

            self.btnCalibrate.setEnabled(True)

            self.btnTestReward.setEnabled(True)

            if event == "ValveCalibrated":

                self.statusLabel.setText("Valve calibration done")

            elif event == "ValveFlushEnded":

                self.statusLabel.setText("Flush stopped (valve closed)")

        if event == "ValveError":

            self.statusLabel.setText(
                f"VALVE ERROR - reward may not have been delivered: "
                f"{details}"
            )

    # =====================================================
    # DISPLAY
    # =====================================================

    def to_pixmap(
        self,
        frame,
        interpolation,
        widget
    ):
        """
        BGR / gray numpy frame -> QPixmap fitted into `widget` with
        the aspect ratio preserved (so widget coordinates map
        linearly to image coordinates).
        """

        if frame.ndim == 2:

            rgb = cv2.cvtColor(
                frame,
                cv2.COLOR_GRAY2RGB
            )

        else:

            rgb = cv2.cvtColor(
                frame,
                cv2.COLOR_BGR2RGB
            )

        max_w, max_h = widget.width(), widget.height()

        if max_w < 50 or max_h < 50:

            max_w, max_h = config.DISPLAY_SIZE

        scale = min(
            max_w / rgb.shape[1],
            max_h / rgb.shape[0]
        )

        rgb = cv2.resize(
            rgb,
            (
                max(1, int(rgb.shape[1] * scale)),
                max(1, int(rgb.shape[0] * scale))
            ),
            interpolation=interpolation
        )

        h, w, ch = rgb.shape

        qimg = QImage(
            rgb.data,
            w,
            h,
            ch * w,
            QImage.Format_RGB888
        )

        # fromImage copies, so `rgb` may be freed afterwards
        return QPixmap.fromImage(qimg)

    def show_frame(self, frame):

        self.last_frame = frame

        self.videoWidget.set_image_size(
            frame.shape[1],
            frame.shape[0]
        )

        self.videoWidget.setPixmap(
            self.to_pixmap(
                frame,
                cv2.INTER_AREA,
                self.videoWidget
            )
        )

    def show_threshold(self, frame):

        self.last_threshold = frame

        self.thresholdWidget.set_image_size(
            frame.shape[1],
            frame.shape[0]
        )

        self.thresholdWidget.setPixmap(
            self.to_pixmap(
                frame,
                cv2.INTER_NEAREST,
                self.thresholdWidget
            )
        )

    def resizeEvent(self, event):

        super().resizeEvent(event)

        #
        # Re-fit the last images when idle (while streaming the
        # next frame does this anyway)
        #
        if self.last_frame is not None:
            self.show_frame(self.last_frame)

        if self.last_threshold is not None:
            self.show_threshold(self.last_threshold)

    # =====================================================
    # CLEANUP
    # =====================================================

    def closeEvent(
        self,
        event
    ):

        try:

            if self.preview_thread:

                self.stop_preview()

        except Exception as e:
            print(f"Preview close error: {e}")

        #
        # Finalizes the video file and CSVs
        #
        try:

            self.stop_tracking()

        except Exception as e:
            print(f"Tracking close error: {e}")

        try:

            if self.valve:

                self.valve.close()

                self.valve = None

        except Exception as e:
            print(f"Bpod close error: {e}")

        try:

            if self.camera:

                self.camera.close()

                self.camera = None

        except Exception as e:
            print(f"Camera close error: {e}")

        event.accept()

    # =====================================================
    # FOLDER SELECTION
    # =====================================================

    def select_save_path(self):

        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Save Directory"
        )

        if folder:

            self.pathEdit.setText(
                folder
            )

    # =====================================================
    # OFFLINE TRACKING
    # =====================================================

    def track_offline(self):

        if self.tracking_active():

            QMessageBox.warning(
                self,
                "Track Offline",
                "Stop the experiment first."
            )

            return

        if getattr(self, "offline_thread", None) is not None:
            return

        #
        # A date folder can hold several sessions, so pick the session's
        # tracking file (its time stamp finds the video and background)
        #
        tracking_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select the session's tracking file",
            self.pathEdit.text().strip(),
            "Tracking files (tracking*.csv)"
        )

        if not tracking_path:
            return

        folder = os.path.dirname(tracking_path)

        stamp = session_files.stamp_from_tracking(tracking_path)

        if stamp is None:

            QMessageBox.warning(
                self,
                "Track Offline",
                "Select the original tracking file of the session "
                f"({config.TRACKING_FILENAME} / tracking_<date>_<time>.csv), "
                "not an updated one."
            )

            return

        try:

            offline_tracking.check_folder(folder, stamp)

        except ValueError as e:

            QMessageBox.warning(self, "Track Offline", str(e))

            return

        settings = {
            "THRESHOLD": self.THRESHOLD,
            "MIN_CONTOUR_AREA": self.MIN_CONTOUR_AREA,
            "MAX_CONTOUR_AREA": self.MAX_CONTOUR_AREA,
            "DETECTION_SCALE": self.DETECTION_SCALE,
            "BRIGHTNESS_COMP": self.BRIGHTNESS_COMP,
            "MORPH_KERNEL_SIZE": self.MORPH_KERNEL_SIZE,
            "BODY_OPEN_SIZE": self.BODY_OPEN_SIZE,
            "TRACK_POLARITY": self.TRACK_POLARITY
        }

        self.offline_thread = offline_tracking.OfflineTrackingThread(
            folder,
            settings,
            self.roi1,
            self.roi2,
            stamp
        )

        self.offline_thread.progress.connect(self.offline_progress)
        self.offline_thread.frame_ready.connect(self.show_frame)
        self.offline_thread.finished_ok.connect(
            lambda msg: self.offline_done("Track Offline", msg, False)
        )
        self.offline_thread.failed.connect(
            lambda msg: self.offline_done("Track Offline", msg, True)
        )

        self.btnOffline.setEnabled(False)

        self.statusLabel.setText("Offline tracking...")

        self.offline_thread.start()

    def offline_progress(self, done, total):

        self.statusLabel.setText(
            f"Offline tracking: {done}/{total} frames"
        )

    def offline_done(self, title, message, failed):

        self.offline_thread.wait()

        self.offline_thread = None

        self.btnOffline.setEnabled(True)

        self.statusLabel.setText(
            "Offline tracking failed" if failed
            else "Offline tracking finished"
        )

        (QMessageBox.critical if failed else QMessageBox.information)(
            self,
            title,
            message
        )

    # =====================================================
    # SAVE ROIS
    # =====================================================

    def save_rois(self):

        folder = self.pathEdit.text().strip()

        if not folder or not os.path.isdir(folder):

            return

        roi_data = []

        for name, roi in (
            ("ROI1", self.roi1),
            ("ROI2", self.roi2)
        ):

            if roi:

                x, y, w, h = roi

                roi_data.append(
                    [name, x, y, w, h]
                )

        df = pd.DataFrame(
            roi_data,
            columns=[
                "ROI",
                "X",
                "Y",
                "Width",
                "Height"
            ]
        )

        df.to_csv(
            os.path.join(
                folder,
                config.ROI_FILENAME
            ),
            index=False
        )

        print("ROIs saved.")

    # =====================================================
    # LOAD ROIS
    # =====================================================

    def load_rois(self):

        folder = self.pathEdit.text().strip()

        roi_file = os.path.join(
            folder,
            config.ROI_FILENAME
        )

        if not folder or not os.path.isfile(roi_file):

            QMessageBox.warning(
                self,
                "Load ROI",
                f"No {config.ROI_FILENAME} found in:\n{folder}"
            )

            return

        try:

            df = pd.read_csv(
                roi_file
            )

            for _, row in df.iterrows():

                roi = (
                    int(row["X"]),
                    int(row["Y"]),
                    int(row["Width"]),
                    int(row["Height"])
                )

                if row["ROI"] in ("ROI1", "ROI2"):

                    self.apply_roi(
                        row["ROI"],
                        roi
                    )

        except (KeyError, ValueError) as e:

            QMessageBox.critical(
                self,
                "Load ROI",
                f"Invalid ROI file:\n{e}"
            )

    # =====================================================
    # LOG EVENTS
    # =====================================================

    def log_event(
        self,
        event_name,
        details=""
    ):

        #
        # No active experiment
        #
        if self.events_file is None:
            return

        with open(
            self.events_file,
            "a",
            newline=""
        ) as f:

            csv.writer(f).writerow(
                [
                    self.now_string(),
                    event_name,
                    details
                ]
            )

    def log_roi_update(
        self,
        roi_name,
        roi
    ):

        if self.roi_file is None:
            return

        frame_number = 0
        reward_state = ""

        if self.tracker is not None:

            frame_number = (
                self.tracker.frame_number
            )

            reward_state = (
                self.tracker.reward_state
            )

        with open(
            self.roi_file,
            "a",
            newline=""
        ) as f:

            csv.writer(f).writerow(
                [
                    self.now_string(),
                    frame_number,
                    roi_name,
                    roi[0],
                    roi[1],
                    roi[2],
                    roi[3],
                    reward_state
                ]
            )

    # =====================================================
    # LOG TRACKING DATA
    # =====================================================

    def log_tracking(
        self,
        frame,
        timestamp,
        tracked,
        x,
        y,
        armed,
        roi1,
        roi2,
        reward_state
    ):

        if self.tracking_writer is None:
            return

        self.tracking_writer.writerow([
            frame,
            timestamp,
            tracked,
            x,
            y,
            armed,
            roi1,
            roi2,
            reward_state
        ])

        self.tracking_rows += 1

        if self.tracking_rows % 30 == 0:

            self.tracking_fh.flush()

    # =====================================================
    # UPDATE FPS DISPLAY
    # =====================================================

    def update_fps(self, fps):

        self.fpsLabel.setText(
            f"FPS: {fps:.1f}"
        )


if __name__ == "__main__":

    app = QApplication(
        sys.argv
    )

    win = MainWindow()

    win.show()

    sys.exit(
        app.exec()
    )
