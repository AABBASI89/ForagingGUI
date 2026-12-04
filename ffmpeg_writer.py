# ffmpeg_writer.py
#
# H.264 / H.265 video recording through an ffmpeg process.
#
# Frames are piped raw into ffmpeg, which encodes them on the GPU (NVIDIA,
# Intel or AMD) or, if there is none, on the CPU. The result is a standard
# .mp4 that DeepLabCut, SLEAP and any video player can open.

import os
import shutil
import subprocess

import numpy as np

import config


# Tried in this order when config.VIDEO_ENCODER is "auto"
AUTO_ENCODERS = (
    "h264_nvenc",
    "h264_qsv",
    "h264_amf",
    "libx264"
)

# Written during the session; survives a crash or power loss (an
# unfinished .mp4 would be unreadable)
RECORDING_SUFFIX = ".recording.mkv"

# Do not flash a console window for every ffmpeg call
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# (encoder, width, height) -> True / False
_probe_cache = {}


def find_ffmpeg():
    """
    Path of the ffmpeg executable, or None.

    config.FFMPEG_PATH, then ffmpeg on PATH, then the copy that comes
    with the imageio-ffmpeg package (installed by setup_mousetrack.bat).
    """

    if config.FFMPEG_PATH:

        return shutil.which(config.FFMPEG_PATH)

    path = shutil.which("ffmpeg")

    if path:

        return path

    try:

        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()

    except Exception:

        return None


def encoder_args(encoder, quality):
    """
    Speed / quality options for one encoder. `quality` is on the usual
    H.264 scale (0-51, lower = better and larger).
    """

    q = str(quality)

    if encoder.endswith("_nvenc"):

        return [
            "-preset", "p4",
            "-rc", "vbr",
            "-cq", q,
            "-b:v", "0"
        ]

    if encoder.endswith("_qsv"):

        return [
            "-preset", "faster",
            "-global_quality", q
        ]

    if encoder.endswith("_amf"):

        return [
            "-quality", "balanced",
            "-rc", "cqp",
            "-qp_i", q,
            "-qp_p", q
        ]

    if encoder == "libx265":

        return [
            "-preset", "ultrafast",
            "-crf", q
        ]

    # libx264
    return [
        "-preset", "veryfast",
        "-crf", q
    ]


def output_args(encoder, quality, fps):
    """
    No B-frames and a keyframe every second: frame N of the video stays
    aligned with row N of tracking.csv, and seeking is fast and exact.
    """

    return [
        "-an",
        "-c:v", encoder,
        *encoder_args(encoder, quality),
        "-bf", "0",
        "-g", str(max(1, int(round(fps)))),
        "-pix_fmt", "nv12" if encoder.endswith("_qsv") else "yuv420p"
    ]


def encoder_works(ffmpeg, encoder, width, height):
    """
    Encode a few blank frames to see if this PC can use the encoder
    (a GPU encoder is listed by ffmpeg even when the GPU is missing).
    """

    key = (encoder, width, height)

    if key not in _probe_cache:

        try:

            result = subprocess.run(
                [
                    ffmpeg,
                    "-v", "error",
                    "-f", "lavfi",
                    "-i", f"color=black:s={width}x{height}:r=30",
                    "-frames:v", "5",
                    *output_args(encoder, 23, 30),
                    "-f", "null",
                    "-"
                ],
                capture_output=True,
                timeout=30,
                creationflags=NO_WINDOW
            )

            _probe_cache[key] = result.returncode == 0

        except (OSError, subprocess.SubprocessError):

            _probe_cache[key] = False

    return _probe_cache[key]


def choose_encoder(ffmpeg, width, height):
    """
    config.VIDEO_ENCODER, or with "auto" the first encoder that works.
    Returns None if none does.
    """

    if config.VIDEO_ENCODER != "auto":

        candidates = (config.VIDEO_ENCODER,)

    else:

        candidates = AUTO_ENCODERS

    for encoder in candidates:

        if encoder_works(ffmpeg, encoder, width, height):

            return encoder

    return None


class FFmpegWriter:
    """
    cv2.VideoWriter look-alike (isOpened / write / release).

    The session is recorded as <name>.recording.mkv and converted
    (copied, not re-encoded) to `path` by release().
    """

    def __init__(self, path, fps, width, height, color=False):

        self.path = path

        self.fps = fps

        self.frame_bytes = width * height * (3 if color else 1)

        base = os.path.splitext(path)[0]

        self.recording_path = base + RECORDING_SUFFIX

        self.log_path = base + "_ffmpeg.log"

        self.proc = None

        self.log = None

        self.encoder = None

        # Set if recording could not start or stopped early
        self.error = None

        self.ffmpeg = find_ffmpeg()

        if self.ffmpeg is None:

            self.error = (
                "ffmpeg not found. Run setup_mousetrack.bat, or set "
                "FFMPEG_PATH in config.py."
            )

            return

        self.encoder = choose_encoder(
            self.ffmpeg,
            width,
            height
        )

        if self.encoder is None:

            self.error = (
                f"Video encoder '{config.VIDEO_ENCODER}' does not work "
                "on this PC (see VIDEO_ENCODER in config.py)."
            )

            return

        command = [
            self.ffmpeg,
            "-y",
            "-loglevel", "warning",
            "-f", "rawvideo",
            "-pix_fmt", "bgr24" if color else "gray",
            "-s", f"{width}x{height}",
            "-r", f"{fps:.6f}",
            "-i", "-"
        ]

        if width % 2 or height % 2:

            # H.264 needs even dimensions
            command += ["-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2"]

        command += output_args(
            self.encoder,
            config.VIDEO_QUALITY,
            fps
        )

        command.append(self.recording_path)

        try:

            self.log = open(self.log_path, "w")

            self.proc = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=self.log,
                creationflags=NO_WINDOW
            )

        except OSError as e:

            self.error = f"Could not start ffmpeg: {e}"

            self.close_log()

    def isOpened(self):

        return self.proc is not None and self.proc.poll() is None

    def write(self, frame):
        """
        Returns False if the frame could not be written.
        """

        if self.proc is None or self.error:

            return False

        try:

            data = np.ascontiguousarray(frame).data

            if data.nbytes != self.frame_bytes:

                raise ValueError("frame size changed")

            self.proc.stdin.write(data)

            return True

        except (OSError, ValueError) as e:

            self.error = (
                f"Video recording stopped early ({e}). "
                f"See {os.path.basename(self.log_path)}."
            )

            return False

    def release(self):

        if self.proc is None:

            return

        try:

            self.proc.stdin.close()

        except OSError:

            pass

        try:

            code = self.proc.wait(timeout=120)

        except subprocess.TimeoutExpired:

            self.proc.kill()

            code = self.proc.wait()

        self.proc = None

        self.close_log()

        if code != 0 and not self.error:

            self.error = (
                f"ffmpeg exited with code {code}. "
                f"See {os.path.basename(self.log_path)}."
            )

        if not self.error:

            self.finalize()

        if not self.error and os.path.getsize(self.log_path) == 0:

            os.remove(self.log_path)

    def finalize(self):
        """
        Copy the finished recording into the final container. On any
        failure the .recording.mkv is kept: it holds the whole video.
        """

        if self.recording_path.lower() == self.path.lower():

            return

        try:

            with open(self.log_path, "a") as log:

                result = subprocess.run(
                    [
                        self.ffmpeg,
                        "-y",
                        "-loglevel", "warning",
                        # Exact constant frame rate (the .mkv rounds
                        # frame times to 1 ms)
                        "-r", f"{self.fps:.6f}",
                        "-i", self.recording_path,
                        "-c", "copy",
                        self.path
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=log,
                    creationflags=NO_WINDOW
                )

            if result.returncode != 0:

                raise OSError(f"ffmpeg exited with code {result.returncode}")

            os.remove(self.recording_path)

        except OSError as e:

            self.error = (
                f"Could not convert the recording to "
                f"{os.path.basename(self.path)} ({e}). The video is in "
                f"{os.path.basename(self.recording_path)}."
            )

    def close_log(self):

        if self.log is not None:

            self.log.close()

            self.log = None
