# config.py
#
# Central settings for the Mousetrack / ForagingGUI project.
# Every value here is read by the code (main.py, tracking.py, camera.py,
# bpod_valve.py, recorder.py, ffmpeg_writer.py, roi_video_widget.py).
#
# The reward valve is driven directly from Python through the Bpod's USB
# serial port (bpod_valve.py). MATLAB and the Arduino are not used.

import os

# =====================================================
# PATHS
# =====================================================

PROJECT_DIR = os.path.dirname(os.path.abspath(__file__))

# Pre-filled in the "Save Directory" box if it exists
DEFAULT_SAVE_DIR = os.path.join(PROJECT_DIR, "Data")

# =====================================================
# CAMERA (FLIR / Spinnaker)
# =====================================================

EXPOSURE_US = 2000
GAIN = 5.4

CAMERA_FPS = 90

# How long GetNextImage waits before giving up (so threads can be stopped)
CAMERA_GRAB_TIMEOUT_MS = 1000

# =====================================================
# DISPLAY
# =====================================================

# Video panels scale with the window (aspect ratio is kept).
# MIN is the smallest a panel can shrink to; SIZE is only used before
# the first layout pass.
DISPLAY_MIN_SIZE = (320, 320)
DISPLAY_SIZE = (640, 640)

# Initial window size as a fraction of the available screen
WINDOW_SCREEN_FRACTION = 0.9

# GUI refresh period for preview and tracking (saving is every frame)
DISPLAY_INTERVAL_S = 0.1

# ROI colors, RGB
ROI1_COLOR_RGB = (0, 255, 0)
ROI2_COLOR_RGB = (255, 0, 0)

# =====================================================
# TRACKING
# =====================================================

NUM_BACKGROUND_FRAMES = 50

THRESHOLD = 15
MIN_CONTOUR_AREA = 1000

# Blobs larger than this are ignored (a shadow or arm across the field
# would otherwise be picked as "the object"). 0 = no limit.
MAX_CONTOUR_AREA = 100000

MORPH_KERNEL_SIZE = 7

# Extra opening (full-resolution px) that erases structures thinner than
# this: wall edges, fixtures, the tail. Without it they can beat the mouse
# in a corner or drag its centroid along a wall. Keep it above the width of
# those structures but well under the mouse body. 0 = off.
BODY_OPEN_SIZE = 30

# Detection runs on an image scaled by this factor (0.1 - 1.0) for speed.
# MIN_CONTOUR_AREA, MORPH_KERNEL_SIZE and BODY_OPEN_SIZE are still given in full-resolution
# pixels; recorded video and reported coordinates stay full resolution.
DETECTION_SCALE = 0.5

# "on": rescale each frame so its overall brightness matches the background
# before subtracting. Stops a lamp / IR panel brightness drift from making
# the whole image look like an object. "off" disables it.
BRIGHTNESS_COMP = "on"

# "both"  : |frame - background|
# "dark"  : object darker than background (silhouette on IR-lit plexiglass)
# "bright": object brighter than background
TRACK_POLARITY = "dark"

# If the object is lost for longer than this, dwell/ROI state is reset
TRACK_LOST_GRACE_S = 0.2

# =====================================================
# REWARD LOGIC
# =====================================================

DWELL_TIME_S = 0.5
REWARD_LOCKOUT_S = 2.0

# The experiment stops automatically after this many trials (= rewards
# earned); the last trial ends at its IR beam break at the reward port. It
# also stops after MAX_SESSION_HOURS, whichever comes first
TOTAL_TRIALS = 50
MAX_SESSION_HOURS = 3.0

# Trial cycle: green ROI (dwell) -> reward -> mouse breaks the IR beam at
# the reward port -> beam clears -> next trial is armed. The red ROI no
# longer gates trials; entries are only logged for post hoc analysis.
STATE_WAIT_GREEN = "WAIT_FOR_GREEN"
STATE_WAIT_IR_BREAK = "WAIT_FOR_IR_BREAK"
STATE_WAIT_IR_CLEAR = "WAIT_FOR_IR_CLEAR"

# =====================================================
# BPOD VALVE (direct USB serial control, no MATLAB / Arduino)
# =====================================================

# "AUTO" finds the Bpod state machine, or give a port such as "COM5"
BPOD_PORT = "AUTO"

# Valve number on the Bpod (1-8)
BPOD_VALVE = 1

# How long the valve opens per reward. Timed by the Bpod itself.
VALVE_OPEN_MS = 500

# What a session records, selected in the GUI (this is the box that is
# ticked at start-up). Tracking is always recorded.
#   "tracking"         tracking only
#   "photometry"       tracking + fiber photometry (sync TTL to the TDT)
#   "opto"             tracking + optostim (opto TTL triggers)
#   "photometry_opto"  tracking + fiber photometry + optostim
SESSION_TYPE = "tracking"

# TTL outputs on the Bpod BNC connectors (1-based BNC number).
# SYNC: one pulse when a fiber photometry experiment starts, wired to a digital IN of the
#       TDT RZ10, to align the photometry recording with the video. The
#       exact start time is logged in session_events (SyncTTL: VideoTime is
#       in the same clock as the Timestamp column of tracking.csv).
# OPTO: one pulse to the optogenetic device each time the chosen trigger
#       happens (optostim sessions; see the checkboxes in the GUI):
#         green ROI: the mouse enters the green ROI while the task is armed
#                    (the GreenEntry that can lead to a reward)
#         red ROI:   the mouse is in the red ROI after the trial has ended
#                    (first time after the IR beam break that follows a reward)
SYNC_BNC = 1
SYNC_TTL_MS = 100

OPTO_BNC = 2
OPTO_TTL_MS = 100

# Initial state of the "Opto TTL" checkboxes
OPTO_TRIGGER_GREEN = False
OPTO_TRIGGER_RED = False

# Behavior port (1-based) with the IR beam break (Port Interface Board).
# "Port In" = beam broken. The Bpod reports it as a digital event.
IR_PORT = 1

# The IR monitor state machine is reloaded this often (seconds)
IR_MONITOR_SLICE_S = 30

# Test IR Sensors plot: seconds of history shown
IR_PLOT_WINDOW_S = 10

# Calibrate Valve: number of openings (each VALVE_OPEN_MS long) and the
# closed time between them
CALIBRATE_PULSES = 50
CALIBRATE_GAP_MS = 200

# Safety limit for the manual Flush valve: the Bpod closes it after this
# even if the program dies
FLUSH_MAX_S = 600

# =====================================================
# RECORDING / SESSION OUTPUT
# =====================================================

# H.264 video written by ffmpeg (ffmpeg_writer.py). While the session runs
# it is recorded as camera_<time>.recording.mkv, which stays readable after a crash,
# and converted to this file when the experiment stops.
VIDEO_FILENAME = "camera.mp4"

# "auto" uses the GPU if there is one (NVIDIA, then Intel, then AMD) and
# otherwise the CPU. Or name one ffmpeg encoder:
#   h264_nvenc / hevc_nvenc   NVIDIA
#   h264_qsv   / hevc_qsv     Intel
#   h264_amf   / hevc_amf     AMD
#   libx264                   CPU
# hevc (H.265) files are 30-50% smaller but need a recent OpenCV / ffmpeg
# on the analysis PC.
VIDEO_ENCODER = "auto"

# 0-51, lower = better quality and larger file. 18 is visually lossless;
# +6 roughly halves the file size.
VIDEO_QUALITY = 24

# "" = ffmpeg on PATH, else the copy installed with imageio-ffmpeg
FFMPEG_PATH = ""

# Max frames buffered for the writer before frames are dropped (and counted)
RECORDER_MAX_QUEUE = 900

# Copy of the background used for the session (for later re-analysis)
BACKGROUND_FILENAME = "background.png"

EVENTS_FILENAME = "session_events.csv"
TRACKING_FILENAME = "tracking.csv"
ROI_HISTORY_FILENAME = "roi_history.csv"
ROI_FILENAME = "rois.csv"

# Files are saved in  <save dir> / <mouse ID> / <date> / , and every file name
# gets the session start time appended (camera_20261209_114614.mp4).
DATE_FOLDER_FORMAT = "%Y%m%d"
SESSION_TIMESTAMP_FORMAT = "%Y%m%d_%H%M%S"
LOG_TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S.%f"
