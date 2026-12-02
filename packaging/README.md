# Windows releases

Use Windows x64 and Python 3.12. Create a dedicated build environment and install
the project dependencies plus `pyinstaller==6.22.3`. The release checked here uses
the versions in `requirements-lock.txt` (omit development tools as desired).

Commit all intended release changes, then run:

```powershell
.\.venv-release-check\Scripts\python.exe packaging/build_windows.py
```

The builder exports **HEAD**, never the working directory. Local calibration,
settings, camera images and uncommitted changes are excluded. The runtime and
offline models are bundled. `dist/` contains a ZIP, SHA-256 checksum, and an
unpacked app. `BUILD.json` records the source commit and dependency versions.

Smoke-test the unpacked executable before publishing (use a temporary, empty
`MONITOR_FOCUS_DATA_DIR` so it cannot alter a user's profiles):

```powershell
$env:MONITOR_FOCUS_DATA_DIR = "$env:TEMP\monitor-focus-release-check"
$exe = Get-ChildItem dist/windows-*/'Monitor Focus'/'Monitor Focus.exe' |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
Start-Process -FilePath $exe.FullName -ArgumentList '--smoke-test', 'D:\smoke-result.json' -Wait
Get-Content D:\smoke-result.json
Remove-Item Env:MONITOR_FOCUS_DATA_DIR
```

The check loads the shipped face models, processes a blank frame, enumerates
screens and opens/closes the actual Qt window. It does not open the camera.
Also manually verify camera tracking and calibration on a Windows machine.
Publish the ZIP and `SHA256SUMS.txt` as GitHub Release assets, tagged `v0.3.0`.

We use a folder bundle so startup does not unpack hundreds of megabytes on
each launch and the dynamically linked Qt libraries remain replaceable.
Users only launch `Monitor Focus.exe`; `_internal` must remain alongside it.
Package license notices are included in `Licenses/`.
