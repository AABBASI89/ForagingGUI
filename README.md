# ForagingGUI (Mousetrack)

A Python/PyQt5 program that runs a hidden-target foraging task for a mouse in an arena. It tracks the mouse in real time from an overhead camera and delivers water rewards through a [Bpod](https://sanworks.io/) state machine.

- **Camera:** FLIR (Teledyne) **Grasshopper 3 USB** camera, controlled through the Spinnaker SDK (PySpin).
- **Reward hardware:** **Bpod state machine**, driven directly over its USB serial port. The valve is opened by the Bpod itself, and an IR beam at the reward port is read through the Bpod. MATLAB and Arduino are not needed to run an experiment.
- **Video:** H.264 recording through ffmpeg, using the GPU if there is one.
- **Analysis:** a MATLAB script (`analyze_tracking.m`) for per-mouse learning analysis.

## Download (no installation)

A ready-to-run Windows build is available on the [Releases page](../../releases) as **`Mousetrack.exe`**. Download it, put it in a folder you can write to, and double-click it. It needs no Python, Anaconda or other packages.

On first run it creates two things next to the exe:

- `config.py`, the settings file ("Save as defaults" in the GUI writes to it)
- `Data/`, the default save folder

The PC still needs the **FLIR/Teledyne USB3 camera driver** (and the Bpod's USB-serial driver, which Windows usually installs by itself). Drivers cannot be bundled into an exe. The Spinnaker SDK itself is not needed.

## How a trial works

1. The mouse has to enter the **green ROI (ROI1)** and stay for the dwell time (default 0.5 s).
2. The Bpod opens the valve and a reward is delivered.
3. The mouse collects it at the reward port and breaks the **IR beam**. When the beam clears again, the next trial is armed.
4. The red ROI (ROI2) does not gate trials. Entries are only logged for analysis.

The experiment stops after `TOTAL_TRIALS` rewards or `MAX_SESSION_HOURS`, whichever comes first.

## Using the program

1. **Initialize** connects the camera and the Bpod. The program still opens without hardware.
2. **Preview** shows the live camera image.
3. **Capture Background** takes the empty-arena image used for tracking. Tracking is background subtraction, so the mouse must not be in the arena.
4. **Draw ROI1 / Draw ROI2** and **Save ROI** (or **Load ROI** to reuse a saved set).
5. Pick the **Session type** (see below; the default is tracking only).
6. Enter the **Mouse ID**, choose the **Save Directory** and press **Start Experiment**. The files go into `<Save Directory>/<Mouse ID>/<date>/` (created automatically), and every file name carries the session start time. **Stop Experiment** ends it early.

Other buttons:

| Button | What it does |
|---|---|
| Test Reward | Opens the valve once (`VALVE_OPEN_MS`) |
| Calibrate Valve | Opens the valve repeatedly so you can weigh the delivered water |
| Start / Stop Flush | Holds the valve open (the Bpod closes it after `FLUSH_MAX_S` even if the program dies) |
| Test IR Sensors | Live strip chart of the IR beam on the Bpod behavior port |
| Track Offline | Re-tracks a finished session against its saved background (see below) |

Tracking and reward settings (threshold, min/max area, detection scale, polarity, dwell, lockout and others) sit in the **Live Settings** panel and can be changed while the experiment is running. **Save as defaults** writes the current values to `config.py`.

### Session types

Tracking and video are recorded in every session. The **Session type** boxes next to the Start button add the TTLs for the other hardware. Exactly one is ticked, and **Tracking only** is ticked at start-up:

| Session type | Sync TTL to the TDT at the start | Opto TTL triggers |
|---|---|---|
| Tracking only (default) | no | no |
| Tracking + Fiber photometry | yes | no |
| Tracking + Optostim | no | yes |
| Tracking + Fiber photometry + Optostim | yes | yes |

The choice is locked while an experiment runs and is logged in the events file (`SessionType`). To start with another type ticked, set `SESSION_TYPE` in `config.py`. The TTL outputs are only used when the session type asks for them, and the experiment will not start if the Bpod lacks a BNC output that the chosen type needs.

### TDT sync and opto TTLs (Bpod BNC outputs)

- **Sync to the TDT RZ10 (fiber photometry sessions):** when you press Start Experiment, the Bpod sends one TTL pulse on **BNC 1** (`SYNC_BNC`, `SYNC_TTL_MS`). Wire it to a digital IN of the RZ10 to align the photometry recording with the video. The exact start time is logged in `session_events_*.csv` as `SyncTTL`, with `VideoTime` in seconds (the same clock as the `Timestamp` column of `tracking.csv`) and the video `Frame`.
- **Opto trigger (optostim sessions):** one TTL pulse on **BNC 2** (`OPTO_BNC`) to the optogenetic device, per trial. Tick where it should start (the boxes next to the Start button are only active in an optostim session):
  - **Green ROI:** when the mouse enters the green ROI while the task is armed (the `GreenEntry` that can lead to a reward).
  - **Red ROI:** when the mouse is in the red ROI after the trial has ended, meaning the first time after the IR beam break that follows a reward.
  - Both can be ticked; neither means no opto TTL. The checkboxes work while the experiment is running. Every trigger is logged as `OptoTrigger` and `OptoTTL` (with `VideoTime` and `Frame`) in the events file.
- **Pulse width:** `Opto TTL (ms)` in Live Settings (default 100 ms). The Bpod runs one thing at a time, so while a pulse is high a reward waits for it to end; keep it short, or shorter than the dwell time.
- The BNC numbers are in `config.py` and the Bpod needs at least two BNC outputs.

### Tracker settings worth knowing

- **Body open (px)** (`BODY_OPEN_SIZE`) removes structures thinner than this, such as wall edges, fixtures and the tail. Without it, a thin strip of wall edge can beat the mouse when it sits in a corner, or drag its centroid along a wall. Keep it above the width of those structures but well under the mouse body. 0 turns it off.
- **Morph kernel**, **Detect scale** (detection runs on a scaled-down image for speed) and **Brightness comp** (stops lamp or IR-panel drift from looking like an object) are also adjustable live.

### Track Offline

Re-runs detection on a recorded session with the current settings, using the background saved in that session. Select the session's `tracking_<date>_<time>.csv`; the video and background with the same time stamp are found automatically, so a date folder with several sessions is fine. It writes `tracking_<date>_<time>_updated.csv` and `camera_<date>_<time>_updated.mp4` next to the originals. It uses the same detection code as live tracking, so the results match what live tracking would have produced with those settings.

## What a session saves

```
<Save Directory>/<Mouse ID>/<yyyymmdd>/
    camera_<yyyymmdd_HHMMSS>.mp4            H.264 video (.recording.mkv while running, kept if the program crashes)
    background_<yyyymmdd_HHMMSS>.png        background used for tracking
    tracking_<yyyymmdd_HHMMSS>.csv          per-frame: Frame, Timestamp, Tracked, X, Y, RewardArmed, InsideROI1, InsideROI2, RewardState
    session_events_<yyyymmdd_HHMMSS>.csv    reward and trial events, including IR beam events
    roi_history_<yyyymmdd_HHMMSS>.csv       ROIs at the start of the session
```

The time stamp is the session start time, so several sessions on the same day share the date folder. Sessions recorded before this layout (plain `camera.mp4`, `tracking.csv`, ...) are still read by Track Offline and the MATLAB script.

`X` and `Y` are in full-resolution camera pixels, and `-1` means the mouse was not tracked in that frame.

## Analysis (MATLAB)

`analyze_tracking.m` expects this folder layout:

```
dataRoot/<mouse ID>/<date folder (one per day)>/tracking_<date>_<time>.csv
```

Each mouse is analyzed separately and sessions are ordered by folder name. If a day folder holds several sessions, the newest is used. The script cleans the tracks (interpolation, Savitzky-Golay smoothing), defines trials as red-ROI-to-red-ROI runs that count as successful if `session_events.csv` logs a reward during the run, and produces trajectories, learning-within-day and across-days figures, timing and running-speed distributions. Set `dataRoot`, `mice` and the other options at the top of the script.

## Running from source

Requirements: Windows, Anaconda or Miniconda, the Spinnaker SDK (for the PySpin wheel and driver) and a Grasshopper 3 USB camera for real experiments.

```
setup_mousetrack.bat      :: creates the "mousetrack" conda env from requirements.txt and installs the PySpin wheel
conda activate mousetrack
python main.py
```

Python 3.12 and the package versions in `requirements.txt` are what the project was developed and tested with. All settings are in `config.py`.

## Building the exe

```
packaging\build_exe.bat
```

This builds `packaging\dist\Mousetrack.exe` with PyInstaller, from the `mousetrack` environment. The icon and PyInstaller spec are in `packaging/`. The built exe is git-ignored, so publish it as a GitHub Release.

## Files

| File | Purpose |
|---|---|
| `main.py` | GUI and experiment control |
| `camera.py` | Spinnaker / Grasshopper 3 camera |
| `tracking.py` | Real-time tracking and reward state machine |
| `offline_tracking.py` | Re-track a saved session |
| `bpod_valve.py` | Bpod valve and IR beam over USB serial |
| `recorder.py`, `ffmpeg_writer.py` | Video recording |
| `settings_panel.py`, `roi_video_widget.py`, `ir_test_dialog.py` | GUI pieces |
| `config.py`, `config_writer.py` | Settings and "Save as defaults" |
| `analyze_tracking.m` | MATLAB learning analysis |
| `packaging/` | Standalone exe build |
