import threading
import time
from PySide6.QtCore import QObject,Signal
from PySide6.QtWidgets import QApplication,QPushButton,QDoubleSpinBox,QSystemTrayIcon
from eye_tracker.types import Observation


class FakeCamera(QObject):
    result = Signal(object)
    diagnostic = Signal(str)
    monitor = Signal(object)
    error = Signal(str)
    finished = Signal()
    def __init__(self,*args):
        super().__init__()
        self.monitor_enabled = threading.Event()
        self.interrupted = False
        self.running = False
    def start(self): self.running = True
    def isRunning(self): return self.running
    def isInterruptionRequested(self): return self.interrupted
    def requestInterruption(self): self.interrupted = True
    def wait(self,timeout):
        self.running = False
        return True


def window(tmp_path,monkeypatch):
    import monitor_focus
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    monkeypatch.setattr(monitor_focus,'Camera',FakeCamera)
    return monitor_focus.Window()


def test_three_main_actions_and_details_only_in_settings(tmp_path,monkeypatch):
    w = window(tmp_path,monkeypatch)
    assert [w.dashboard.start.text(),w.dashboard.calibrate.text(),w.dashboard.validate.text()] == [
        'LOCK IN','재보정','정확도 검증']
    assert not w.dashboard.findChildren(QDoubleSpinBox)
    assert not w.settings_window.isVisible()
    w.open_settings()
    assert w.settings_window.isVisible()
    assert w.settings_window.findChildren(QDoubleSpinBox)
    w.settings_window.close()
    assert not w.settings_window.isVisible()
    w.close()


def test_start_toggles_camera_and_dimming_together(tmp_path,monkeypatch):
    w = window(tmp_path,monkeypatch)
    w.dashboard.start.click()
    camera = w.worker
    assert camera.running and w.enabled.isChecked()
    assert w.dashboard.start.text() == 'STOP'
    w.dashboard.start.click()
    assert camera.interrupted and not w.enabled.isChecked()
    assert all(not overlay.isVisible() for overlay in w.overlays)
    camera.running = False
    camera.finished.emit()
    assert w.worker is None and w.dashboard.start.text() == 'LOCK IN'
    w.close()


def test_recalibration_starts_camera_then_begins_after_first_frame(tmp_path,monkeypatch):
    w = window(tmp_path,monkeypatch)
    w.dashboard.calibrate.click()
    assert w.worker.running and w.pending_session == 'calibrate'
    w.worker.result.emit(Observation(timestamp=time.monotonic(),face_count=0))
    assert w.mode == 'calibrate' and w.pending_session is None
    assert not w.dashboard.calibrate.isEnabled()
    camera = w.worker
    w.stop()
    camera.running = False
    camera.finished.emit()
    w.close()


def test_close_hides_to_tray_but_exit_stops_camera(tmp_path,monkeypatch):
    import monitor_focus
    w = window(tmp_path,monkeypatch)
    class Tray:
        visible = True
        def isVisible(self): return self.visible
        def hide(self): self.visible = False
        def setIcon(self,*args): pass
        def setToolTip(self,*args): pass
    class Action:
        def setText(self,*args): pass
        def setEnabled(self,*args): pass
    w.tray,w.tray_toggle = Tray(),Action()
    w.show()
    w.toggle_operation()
    camera = w.worker
    w.close()
    assert not w.isVisible() and w.tray.isVisible()
    assert camera.running and not camera.interrupted
    w.show_window()
    assert w.isVisible()
    monkeypatch.setattr(QApplication.instance(),'quit',lambda:None)
    w.request_quit()
    assert camera.interrupted and not w.tray.isVisible()
    assert not w.isVisible()
