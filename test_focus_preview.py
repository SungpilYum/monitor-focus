import numpy as np
from PySide6.QtWidgets import QApplication,QLabel
from app_ui import MonitorMap
from eye_tracker.types import Monitor,Rect,Observation


def monitors():
    return [Monitor(0,'A',Rect(0,0,1000,1000)),Monitor(1,'B',Rect(1000,0,1000,1000))]


def test_preview_shades_others_during_acquisition_and_resets():
    app = QApplication.instance() or QApplication([])
    view = MonitorMap(monitors())
    view.set_preview()
    assert view.targets == {0:0.,1:0.}
    view.set_preview(0,.5)
    view.animate(.2)
    assert view.darkness == {0:0.,1:.5}
    assert not view.locked
    view.set_preview(0,1,True)
    view.animate(.2)
    assert view.darkness == {0:0.,1:1.} and view.locked
    view.set_preview(1,0)
    view.animate(.3)
    assert view.darkness == {0:0.,1:0.}
    view.close()


def test_preview_precedes_real_dimming_and_dashboard_has_no_slogan(tmp_path,monkeypatch):
    import monitor_focus
    from profiles import MonitorDirectionModel
    from test_app_ui import FakeCamera
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    clock = [100.]
    monkeypatch.setattr(monitor_focus.time,'monotonic',lambda:clock[0])
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    w.hold_time.setValue(2)
    w.model = MonitorDirectionModel([{'monitor':0,'mean':[0,0],'covariance':[[9,0],[0,9]]}])
    w.enabled.setChecked(True)
    w.worker = FakeCamera()
    w.worker.start()
    w.dashboard.map.monitors = monitors()
    def observe():
        w.observe(Observation(timestamp=clock[0],face_count=1,
            features=np.array([0,0,0,0,0,60.]),quality=1))
    observe()
    clock[0] = 101
    observe()
    assert w.dashboard.map.targets[1] == .5
    assert all(o.fader.target==0 for o in w.overlays)
    assert w.dashboard.pill.text()=='FOCUSING'
    clock[0] = 102.1
    observe()
    assert w.dashboard.map.targets[1]==1 and w.dashboard.map.locked
    assert w.dashboard.pill.text()=='LOCKED IN'
    w.show()
    app.processEvents()
    assert not w.dashboard.message.isVisible()
    assert not w.dashboard.summary.isVisible()
    assert not w.dashboard.footer.isVisible()
    assert not w.dashboard.findChildren(QLabel,'headline')
    assert not w.dashboard.findChildren(QLabel,'eyebrow')
    w.worker = None
    w.close()
