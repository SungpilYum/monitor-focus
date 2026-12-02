# Monitor Focus

**Keep your attention on one screen. Let the others gently fade.**

English · [한국어](README.ko.md)

## Download for Windows

**[Download the ready-to-run Windows app](https://github.com/SungpilYum/monitor-focus/releases/latest)**

1. Download **Monitor-Focus-0.3.5-Windows-x64.zip** from the release's Assets.
2. Right-click the ZIP → **Extract All**.
3. Double-click **Monitor Focus.exe** in the extracted folder.
4. Choose **Recalibrate**, then **LOCK IN**.

No Python, Git, terminal, or installation is needed. Keep the EXE and `_internal`
folder together. Requires Windows 10/11 x64, a webcam and multiple monitors.
Settings and calibration stay in your Windows user account across app updates.
The source files below are for developers; **Code → Download ZIP** is source code.

Monitor Focus is a Windows system-tray app for multi-monitor workspaces.
It uses an ordinary webcam to estimate which screen you are focusing on,
then gradually dims the other screens. Look around and they brighten again,
twice as fast as they dim.

![Monitor Focus dashboard in English](assets/dashboard-en.png)

## Features

- **Head-first tracking:** Kalman fusion prioritizes head direction and adds
  eye measurements when available. Missing eyes do not discard a usable head pose.
- **Personal screen mapping:** calibration links observed directions directly
  to monitor identities instead of requiring accurate pixel-level gaze tracking.
- **Noise-based edge buffers:** 9-point calibration measures screen boundaries
  and within-target jitter separately. Screen edges, gaps and uncertain directions
  hold the existing focus and pause deepening instead of restoring every screen.
- **Progressive dimming:** sustained focus makes other screens darker over time.
- **Away dimming:** after no face has been detected for 5 seconds, all screens
  gently dim. When a face returns, every screen brightens at the faster restore
  rate and normal focus detection starts again. Adjust the delay in Settings.
- **Three main actions:** LOCK IN / STOP, Recalibrate, and Check accuracy.
- **Visual focus acquisition:** all screen icons start light gray. While you
  look at one screen, only the other icons gradually darken over the focus-delay
  interval. LOCKED IN adds a mint outline to the focused screen. This is a
  preview of focus detection, independent of actual display dimming.
- **On-screen tracking feedback:** choose a full screen border, top line or
  bottom line. The border grows from all four corners with actual dimming,
  becoming brighter and thicker until it encloses the focused screen. Tracking
  loss emits light waves inward from the fixed indicator and gradually changes it to a warning color
  (red by default), reaching that color before the hold expires. Shape, normal
  and warning colors, thickness, opacity and waves are configurable in Settings.
  The indicator sits flush against the screen edge by default and fades to
  transparent inward. Set the edge distance from 0 to 100 px to move it inward.
  Top and bottom bars also fade out smoothly at both ends.
  Warning waves use a continuous soft glow, rounded corners and tapered ends.
- **Scroll-safe settings:** wheel and touchpad gestures scroll the settings
  page without changing any values or dropdown selections, including open lists.
- **Portrait/sideways cameras:** stop tracking and choose 0°, 90° clockwise,
  180° or 90° counterclockwise under Camera image rotation. Rotation is applied
  before face detection and to live monitoring. Check that your face is upright,
  then calibrate a new profile after changing orientation. Existing unrotated
  profiles remain compatible and their calibration data is preserved.
- **Persistent profiles:** accepted calibration sessions accumulate. Candidates
  are kept only when they pass the validation rules.
- **English and Korean:** switch immediately in Settings; the choice is saved.
- **Optional live monitoring:** camera preview, estimated 3D head pose and
  head/eye/fused direction arrows.
- **System tray:** closing the window keeps the app running. Use Quit in the
  tray menu to release the camera and restore all screens.

## Requirements

- Windows 10/11, a webcam, and at least two displays in extended-desktop mode.
- For source installation only: Python **3.12 recommended**, Git, and internet
  access for dependency installation. The Windows release bundles everything;
  tracking runs locally without downloading models.

This is an early desktop prototype. Webcam placement, reflections, lighting,
head pose and display arrangement affect performance. It estimates attention;
it is not a precision or medical eye tracker. The 3D view shows a canonical
face model fitted to your estimated pose, not a personalized anatomical scan.

## Run from source (developers)

Clone or download the repository. In PowerShell, from its directory:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\monitor-focus.exe
```

The installer obtains the gaze engine from a pinned upstream Git commit; do
not remove Git from PATH during installation. The `monitor-focus.exe` above is
the Python environment's launcher; the standalone app is available in Releases.

After installation, double-click **Monitor Focus.vbs** to launch without a
console window. **Start Monitor Focus.cmd** is an alternative if Windows Script
Host is unavailable. Repeated launches open the existing window. Both launchers
expect the `.venv` created above. A desktop shortcut can also target
`.venv\Scripts\pythonw.exe` with `monitor_focus.py` as its quoted argument.

For a version-pinned development environment:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
```

## First use

1. Open **Settings (⚙)** and choose **English** or **한국어** under Language.
2. Fix the webcam in its usual position. Select a camera/profile in Settings
   if the defaults do not match your setup.
3. Choose **Recalibrate** and naturally look at each dot. A separate accuracy
   check follows automatically. Short captures may extend; Space retries a
   point and Esc cancels the current attempt.
   The head-first method uses 9 training targets and 5 separate validation targets
   per screen (about 50 seconds per screen). An existing profile needs one new
   9-point calibration to enable boundary buffers; its old model stays usable
   until a new model is accepted.
4. Use **LOCK IN** to enable tracking and dimming. The same button becomes
   **STOP**. Calibration/checking starts the camera if needed.
5. Use **Check accuracy** after posture or lighting changes. If the camera or
   display layout changes, create a separate profile and recalibrate.

All timing, maximum darkness, camera/profile controls, detailed diagnostics,
tracking methods and 3D monitoring live in Settings. Default dimming begins
after 3 seconds of sustained focus, starts at zero darkness,
and deepens over 30 seconds using an exponential curve. Darkness increases very
slowly at first, then accelerates toward the configured maximum.
The normalized curve is `(exp(4*t/T)-1)/(exp(4)-1)` for `0 <= t <= T`.
At 25% / 50% / 75% of the focus time it reaches approximately 3% / 12% / 36%
of maximum darkness. Away-dimming transitions use the same accelerating curve.
Brightening keeps its faster linear restore rate; the same fixed opacity change
is restored in half the nominal dimming transition time.
Existing user settings are preserved across upgrades.

The app's mint corner brackets move toward the screen icon during acquisition.
They join into a glowing outline only after a non-focused display actually
receives visible dimming. The top-edge indicator is separate: it follows actual
overlay darkness, not acquisition progress. Brief losses under 0.4 seconds are
ignored; longer losses shorten the indicator over 3 seconds. This is tracking
feedback, not a measurement of attention or a replacement for the existing
focus/away rules. The line does not intercept clicks or keyboard focus.

When focus is already locked, **Hold locked focus and warn on face loss** keeps
that screen and its current dimming for a configurable period (default 30 seconds,
0 disables, maximum 300). Deepening pauses. Inward light waves warn of tracking
loss while the fixed indicator shrinks across the hold period. The wave becomes
stronger and reaches further inward as loss continues; the warning color is
reached before expiry. The old shake toggle is preserved as the wave toggle.
Seeing the face again ends the grace; a confident look at another screen still
uses the existing screen-switch rules. After expiry, focus is released and the
ordinary away timer takes effect (it has counted from the start of face loss).
Before any lock, normal absence behavior is unchanged. Camera errors and Stop
still restore all screens. Changing this duration does not itself unlock focus.

Away dimming uses received camera observations, not just an inability to map a
gaze direction. A visible face with uncertain gaze does not count as absence.
Calibration pauses away dimming. Camera errors, stopped frames or a covered/dark
lens do not accumulate confirmed absence; stopping the app restores all screens.

The tray menu offers Open, Start/Stop focus, Settings, and Quit. Launching the
app again opens the existing window instead of starting another camera session.

## Calibration and validation

### Boundary-aware focus (v0.2)

Nine targets cover the center, four corners and four edge midpoints (3% inset).
The model fits a convex polygon in yaw/pitch space for each screen. Buffer widths
use twice the 95th-percentile jitter projected perpendicular to each edge, with
a 0.15-degree noise floor. Only differences within the same target/session count
as jitter. Different target directions are never treated as measurement noise.
No 3D monitor plane or physical screen dimensions are required.

In Settings, **Screen-switch sensitivity** chooses a 3× / 2× / 1.25× noise multiplier
for Low / Normal / High. The control becomes available after boundary calibration.
Overlapping regions are treated conservatively as buffers. A model is rejected
if noise consumes its calibrated center, targets are missing, or validation has
less than 70% confident interior coverage on any screen.

Once focus is established, edges, inter-screen gaps, out-of-range directions and
missing gaze features keep the existing focus while a face remains observable.
The actual displayed darkness and the concentration clock both pause. A clear
interior match on another screen must persist for 0.2 seconds and at least three
observations to release focus; the new screen then starts its normal focus delay.
Short false switches and boundary oscillation do not reset concentration.
Face absence still follows the away-dimming rule; camera failure or Stop restores
all screens. Before initial focus, buffers never acquire a screen.

Legacy sessions/models are preserved. Boundary geometry uses only accepted
9-point sessions, and the prior model is backed up on the first schema upgrade.
That one-time upgrade may tie existing accuracy, but cannot lower the mean score
and must pass the per-screen accuracy/coverage checks. Later boundary calibrations
again require the normal accuracy improvement. Recognition accuracy includes a
unique in-screen boundary match; **confident interior coverage** separately reports
how often an observation was decisive enough to acquire/switch screens.

Each accepted session adds numeric training samples to its profile. Validation
samples are kept separately and never used to fit the model. Sessions/screens
are weighted equally when scoring candidates. By default an update must improve
mean validation accuracy by more than 0.5 percentage points while lowering no
screen by more than 2 points. A first model needs at least 85% mean accuracy and
70% on every screen. Rejected or cancelled candidate samples are discarded.

These rules compare the collected checks. They do **not** guarantee equivalent
accuracy during future work. Collect different natural postures and times of
day, and pay attention to incorrect dimming as well as the score.

## Data and privacy

- Camera frames are processed in memory; the app does not save video or photos.
- Profiles store numeric pose/direction samples, targets, validation results,
  and models. Recent diagnostic snapshots may contain numeric pose features.
- New installations store data in `%LOCALAPPDATA%\MonitorFocus` on Windows.
  Existing source checkouts with a `data` folder keep using it for compatibility.
- Set `MONITOR_FOCUS_DATA_DIR` to choose a different data location.
- `.gitignore` excludes local data, environments, logs and the reference checkout.
  Do not manually upload your private profile/diagnostic files.

## Development

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m build
```

Tests use synthetic geometry and camera doubles; they do not start your webcam.
The Windows CI workflow runs the suite with Qt's offscreen backend. A physical
multi-display integration test is skipped on single-display test hosts.

Historical implementation notes: [Korean development notes](docs/DEVELOPMENT.ko.md).

## License and acknowledgements

Monitor Focus was developed by SungpilYum with AI-assisted coding by
**OpenAI Codex**, including implementation, debugging, testing, and documentation.
Product direction and hands-on webcam validation were provided by SungpilYum.

MIT — see [LICENSE](LICENSE). The face-landmark engine is based on
[bugraskl/eye-tracker](https://github.com/bugraskl/eye-tracker), pinned to commit
`9644527092573c24f6020dda2df447a74bea29af`. It includes separately licensed
model data. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
