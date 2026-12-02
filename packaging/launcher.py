"""Windowed release entry point; --smoke-test exercises the bundled runtime."""
import json
import os
from pathlib import Path
import sys
import traceback


def run():
    if len(sys.argv) == 3 and sys.argv[1] == '--smoke-test':
        import numpy as np
        from PySide6.QtWidgets import QApplication
        from eye_tracker.vision.backends import available_backends
        from fusion import FusionBackend
        from monitor_focus import Window, DATA
        app = QApplication([])
        backend = FusionBackend()
        observation = backend.process(np.zeros((480,640,3),dtype=np.uint8),0.)
        backend.close()
        window = Window()
        window.show()
        app.processEvents()
        result = dict(ok=True,backends=available_backends(),screens=len(window.monitors),
                      blank_frame_faces=observation.face_count,data_dir=str(DATA),
                      window_visible=window.isVisible(),frozen=bool(getattr(sys,'frozen',False)))
        window.close()
        Path(sys.argv[2]).write_text(json.dumps(result),encoding='utf-8')
        return 0
    from monitor_focus import main
    return main()


if __name__ == '__main__':
    try:
        sys.exit(run())
    except Exception:
        log = Path(os.environ.get('LOCALAPPDATA',Path.home()))/'MonitorFocus'/'startup-error.log'
        log.parent.mkdir(parents=True,exist_ok=True)
        log.write_text(traceback.format_exc(),encoding='utf-8')
        from PySide6.QtWidgets import QApplication, QMessageBox
        app = QApplication.instance() or QApplication([])
        QMessageBox.critical(None,'Monitor Focus',f'Unable to start. Details:\n{log}')
        sys.exit(1)
