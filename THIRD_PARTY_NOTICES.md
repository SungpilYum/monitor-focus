# Third-party notices

Monitor Focus uses **Eye Tracker** by Buğra Şıkel as its face-landmark and
legacy gaze-model dependency. The source is pinned to commit
`9644527092573c24f6020dda2df447a74bea29af`:

- Source: https://github.com/bugraskl/eye-tracker
- License: MIT
- Upstream license: https://github.com/bugraskl/eye-tracker/blob/9644527092573c24f6020dda2df447a74bea29af/LICENSE

The upstream dependency includes Google's face landmark/geometry model data
(Apache-2.0) and the YuNet face detector (MIT). Its original notices and full
license texts are distributed with that dependency. They must also be retained
in any future bundled executable distribution:

- https://github.com/bugraskl/eye-tracker/blob/9644527092573c24f6020dda2df447a74bea29af/src/eye_tracker/vision/models/NOTICE.md
- https://github.com/bugraskl/eye-tracker/tree/9644527092573c24f6020dda2df447a74bea29af/src/eye_tracker/vision/models/licenses

## Eye Tracker's MIT notice

Copyright (c) 2026 Buğra Şıkel

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

Monitor Focus also depends on NumPy, OpenCV, PySide6 and platformdirs. Their
respective license notices remain in the installed packages. This repository
does not vendor or modify those packages. Review all bundled dependency notices
when creating a standalone binary.

## Windows binary distribution

The Windows release includes a `Licenses` directory containing dependency
license files and bundled model notices. Qt for Python (PySide6/Shiboken6) and
Qt are used under their applicable open-source LGPL/GPL terms. The application
uses dynamic libraries in `_internal`; compatible replacement libraries can be
substituted there. Monitor Focus does not modify Qt or PySide6. Reverse
engineering for debugging modifications to those LGPL libraries is permitted.

- Qt for Python source and licensing: https://code.qt.io/pyside/pyside-setup.git/
- Qt source: https://download.qt.io/archive/qt/
- Qt for Python source releases: https://download.qt.io/official_releases/QtForPython/
- LGPL v3: https://www.gnu.org/licenses/lgpl-3.0.html

The exact bundled package versions are recorded in `BUILD.json`.
