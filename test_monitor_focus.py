from monitor_focus import Dwell


def test_sideways_camera_rotation_is_applied_before_inference_and_preview(monkeypatch):
    import numpy as np
    import monitor_focus
    from eye_tracker.types import Observation
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    source = np.arange(2*3*3,dtype=np.uint8).reshape(2,3,3)
    for angle,turns in ((0,0),(90,-1),(180,2),(270,1)):
        assert np.array_equal(monitor_focus.rotate_camera_frame(source,angle),np.rot90(source,turns))
    processed,packets = [],[]
    class Backend:
        def process(self,frame,timestamp):
            processed.append(frame.copy())
            return Observation(timestamp=timestamp,face_count=0,frame_size=(frame.shape[1],frame.shape[0]))
        def close(self): self.closed=True
    class Capture:
        def isOpened(self): return True
        def set(self,*args): pass
        def read(self): return True,source
        def release(self): self.released=True
    backend,cap = Backend(),Capture()
    monkeypatch.setattr(monitor_focus,'FusionBackend',lambda:backend)
    monkeypatch.setattr(monitor_focus.cv2,'VideoCapture',lambda *args:cap)
    monkeypatch.setattr(monitor_focus,'preview_image',lambda frame,packet:frame.copy())
    worker = monitor_focus.Camera(0,fusion=True,rotation=90)
    monkeypatch.setattr(worker,'isInterruptionRequested',lambda:bool(processed))
    worker.monitor_enabled.set()
    worker.monitor.connect(packets.append)
    worker.run()
    assert np.array_equal(processed[0],np.rot90(source,-1))
    assert np.array_equal(packets[0]['image'],processed[0])
    assert backend.closed and cap.released


def test_camera_rotation_preserves_old_profiles_and_separates_rotated_calibration(tmp_path,monkeypatch):
    import json
    import monitor_focus
    from PySide6.QtWidgets import QApplication
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    original = w.context()
    assert 'camera_rotation' not in original
    w.profile['context']=original
    w.store.save(w.profile_select.currentData(),w.profile)
    w.camera_rotation.setCurrentIndex(w.camera_rotation.findData(90))
    assert w.context()['camera_rotation']==90 and w.model is None
    assert w.store.load(w.profile_select.currentData())['context']==original
    assert json.loads((tmp_path/'settings.json').read_text())['camera_rotation']==90
    w.sync_profile_engine()
    assert w.camera_rotation.currentData()==0 and w.context()==original
    w.set_profile_locked(True)
    assert not w.camera_rotation.isEnabled()
    w.close()


def test_reconstruction_requests_hd_without_changing_legacy_capture():
    import cv2
    from monitor_focus import configure_capture
    class Capture:
        def __init__(self): self.values = {}
        def set(self, key, value): self.values[key] = value
    cap = Capture()
    configure_capture(cap, True)
    assert cap.values[cv2.CAP_PROP_FRAME_WIDTH] == 1280
    assert cap.values[cv2.CAP_PROP_FRAME_HEIGHT] == 720
    configure_capture(cap, False)
    assert cap.values[cv2.CAP_PROP_FRAME_WIDTH] == 640


def test_live_failure_is_visible_and_recorded(tmp_path, monkeypatch):
    import json
    import monitor_focus
    from eye_tracker.types import Observation
    from PySide6.QtWidgets import QApplication
    monkeypatch.setattr(monitor_focus, 'DATA', tmp_path)
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    w.set_tracking_reason('2번 눈 영상 크기 부족 | 눈 너비 13.0/5.0px (최소 8px)')
    import time
    w.observe(Observation(timestamp=time.monotonic(),face_count=1,frame_size=(1280,720)))
    assert '눈 영상 크기 부족' in w.status.text()
    report = json.loads((tmp_path/'live-diagnostics.json').read_text(encoding='utf-8'))
    assert report['frame_size'] == [1280,720]
    assert not report['usable']
    w.close()


def test_short_glance_does_not_switch():
    d = Dwell()
    assert d.update(0, 0) is None
    assert d.update(0, .31) == 0
    assert d.update(1, .4) is None
    assert d.update(0, .5) is None
    assert d.update(1, .6) is None
    assert d.update(1, .91) == 1


def test_tracking_loss_requires_fresh_dwell():
    d = Dwell()
    d.update(0, 0)
    assert d.update(0, .31) == 0
    assert d.update(None, .4) == 0
    assert d.update(None, 1.11) is None
    assert d.update(0, 1.2) is None
    assert d.update(0, 1.51) == 0


def test_long_focus_and_scanning():
    d = Dwell(3)
    for t in range(12):
        assert d.update(t % 2, t) is None
    assert d.update(0, 12) is None
    assert d.update(0, 14.9) is None
    assert d.update(0, 15) == 0
    assert d.update(1, 15.1) is None
    assert d.update(1, 18.1) == 1


def test_short_blink_keeps_dimming_and_long_closure_restores():
    d = Dwell(1)
    d.update(0, 0)
    assert d.update(0, 1) == 0
    assert d.update(None, 1.1, blink=True) == 0
    assert d.update(None, 1.3, blink=True) == 0
    assert d.update(0, 1.4) == 0
    assert d.update(None, 2, blink=True) == 0
    assert d.update(None, 2.71, blink=True) is None
    assert d.update(0, 2.8) is None
    assert d.update(0, 3.81) == 0


def test_blink_time_does_not_count_as_looking_and_switch_still_restores():
    d = Dwell(1)
    d.update(0, 0)
    assert d.update(None, .5, blink=True) is None
    assert d.update(0, .8) is None
    assert d.update(0, 1.1) is None
    assert d.update(0, 1.31) == 0
    assert d.update(None, 1.4, blink=True) == 0
    assert d.update(1, 1.6) is None


def test_brief_tracking_gap_survives_without_blink_flag():
    d = Dwell(1)
    d.update(0, 0)
    d.update(0, 1)
    assert d.update(None, 1.1) == 0
    assert d.update(0, 1.3) == 0
    assert d.update(None, 2) == 0
    assert d.update(None, 2.71) is None


def test_observation_quality_dropout_keeps_overlay_then_times_out(tmp_path, monkeypatch):
    import monitor_focus
    from eye_tracker.types import Observation
    from PySide6.QtWidgets import QApplication
    monkeypatch.setattr(monitor_focus, 'DATA', tmp_path)
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    w.face_loss_delay.setValue(0)  # Exercise the original brief-gap policy.
    w.enabled.setChecked(True)
    w.dwell.update(0, 1)
    w.dwell.update(0, 5)
    w.apply_dimming(0)
    # Realistic blink: no feature vector, no face, quality zero, blink flag false.
    monkeypatch.setattr(monitor_focus.time, 'monotonic', lambda: 5.1)
    w.observe(Observation(timestamp=5.1, face_count=0))
    assert w.dimmed_active == 0
    monkeypatch.setattr(monitor_focus.time, 'monotonic', lambda: 5.81)
    w.observe(Observation(timestamp=5.81, face_count=0))
    assert w.dimmed_active is None
    w.close()


def test_overlay_restores_on_disable_and_stale_camera(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QApplication
    import monitor_focus
    from monitor_focus import Window
    monkeypatch.setattr(monitor_focus, 'DATA', tmp_path)
    app = QApplication.instance() or QApplication([])
    w = Window()
    w.enabled.setChecked(True)
    w.apply_dimming(0,now=10)
    w.apply_dimming(0,now=25)
    assert all(o.isVisible() == (i != 0) for i, o in enumerate(w.overlays))
    w.enabled.setChecked(False)
    assert all(not o.isVisible() for o in w.overlays)
    w.apply_dimming(0)
    w.advance()
    assert all(not o.isVisible() for o in w.overlays)
    w.close()


def test_insufficient_second_target_pauses_and_retry_preserves_previous_data(tmp_path, monkeypatch):
    import json
    import monitor_focus
    from PySide6.QtWidgets import QApplication
    from eye_tracker.types import Observation
    monkeypatch.setattr(monitor_focus, 'DATA', tmp_path)
    clock = [100.]
    monkeypatch.setattr(monitor_focus.time, 'monotonic', lambda: clock[0])
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    w.mode = 'calibrate'
    w.tasks = [(w.monitors[0],(.5,.5)),(w.monitors[-1],(.5,.5))]
    w.task_index = -1
    w.samples, w.targets, w.rows = [], [], []
    w.next_target()
    w.samples.append([1]*12)
    w.targets.append([100,100])
    w.next_target()
    w.samples.append([2]*12)
    w.targets.append([200,200])
    w.point_count = 1
    w.tracking_reason = '2번 눈 홍채 광선·안구 교점 없음'
    clock[0] = 104
    w.observe(Observation(timestamp=104,face_count=1))
    w.advance()
    assert w.mode == 'calibrate' and not w.waiting_for_retry
    clock[0] = 110.1
    w.advance()
    assert w.mode == 'calibrate' and w.waiting_for_retry
    report = json.loads((tmp_path/'calibration-diagnostics.json').read_text(encoding='utf-8'))
    assert report['reasons'][w.tracking_reason] == 1
    assert 'Space' in w.target.detail
    w.retry_target()
    assert not w.waiting_for_retry and w.point_count == 0
    assert w.task_index == 1
    assert w.samples == [[1]*12] and w.targets == [[100,100]]
    w.close()
