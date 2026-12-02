import numpy as np
from face_loss import LockedFaceLoss
from focus_indicator import TrackingFeedback


def test_grace_only_starts_after_lock_and_expires_without_restarting():
    grace = LockedFaceLoss()
    assert not grace.update(False,0,None,10)
    assert grace.update(False,1,0,10)
    assert grace.update(False,10.9,0,10)
    assert not grace.update(False,11,0,10) and grace.expired
    assert not grace.update(False,12,0,10) and grace.expired
    assert not grace.update(True,12.1,0,10)
    assert grace.update(False,13,0,10)
    assert not grace.update(False,13.1,0,0)


def test_warning_line_remains_visible_until_configured_hold_ends():
    feedback = TrackingFeedback()
    feedback.update(True,0,.8)
    feedback.update(False,1,0,loss_seconds=20)
    assert feedback.update(False,12,0,loss_seconds=20)>0
    assert feedback.shaking
    assert feedback.update(False,21,0,loss_seconds=20)==0


def test_locked_loss_preserves_focus_opacity_and_clock_then_away_resumes(tmp_path,monkeypatch):
    import monitor_focus
    from PySide6.QtWidgets import QApplication
    from eye_tracker.types import Observation
    from profiles import MonitorDirectionModel
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    clock = [10.]
    monkeypatch.setattr(monitor_focus.time,'monotonic',lambda:clock[0])
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    w.model = MonitorDirectionModel([{'monitor':0,'mean':[0,0],'covariance':[[9,0],[0,9]]}])
    w.enabled.setChecked(True)
    w.face_loss_delay.setValue(10)
    w.dwell.update(0,0)
    w.dwell.update(0,4)
    w.face_loss_delay.setValue(12)
    assert w.dwell.active==0
    w.face_loss_delay.setValue(10)
    w.apply_dimming(0,now=4)
    w.apply_dimming(0,now=9)
    # Exercise a genuinely dark nonfocused screen even on a one-screen test host.
    w.overlays.append(monitor_focus.Dimmer(w.monitors[0].rect))
    w.overlays[-1].set_darkness(.5,immediate=True)
    for o in w.overlays: o.animate(1,w.strength.value()/100,w.fade_time.value())
    original = [o.fader.current for o in w.overlays]
    elapsed = w.focus_depth.elapsed
    def missing():
        w.observe(Observation(timestamp=clock[0],face_count=0))
    missing()
    clock[0]=17
    missing()
    assert w.face_loss_holding and not w.absence_active and w.dimmed_active==0
    assert [o.fader.target for o in w.overlays]==original
    assert w.focus_depth.elapsed==elapsed
    # A detected face with no usable pose also triggers the visible loss warning.
    clock[0]=17.2
    w.observe(Observation(timestamp=17.2,face_count=1,quality=0))
    assert w.face_loss_holding and w.dimmed_active==0
    # Even a release/away request must not clear dimming during the warning.
    w.apply_dimming(None,now=17.3,absent=True)
    w.animate_dimming()
    assert [o.fader.current for o in w.overlays]==original
    assert w.overlays[-1].isVisible()
    assert not w.absence_active and w.focus_depth.elapsed==elapsed
    w.update_focus_preview(None,0,clock[0])
    assert '3s' in w.dashboard.pill.text()
    assert not w.dashboard.message.isHidden()
    # Delayed frames and usable but out-of-calibration poses also retain dimming.
    clock[0]=17.4
    w.observe(Observation(timestamp=15,face_count=1))
    assert w.face_loss_holding and w.dimmed_active==0
    clock[0]=17.5
    w.observe(Observation(timestamp=17.5,face_count=1,quality=1,
        features=np.array([170,170,0,0,0,60.])))
    assert w.face_loss_holding and w.dimmed_active==0
    assert [o.fader.current for o in w.overlays]==original
    # A timeout that predates the warning must not unlock on recovery.
    w.dwell.blink_since=9
    clock[0]=18
    w.observe(Observation(timestamp=18,face_count=1,quality=1,
        features=np.array([0,0,0,0,0,60.])))
    assert not w.face_loss_holding and w.dimmed_active==0
    w.update_focus_preview(0,0,clock[0])
    assert w.dashboard.pill.text()=='LOCKED IN'
    assert w.dashboard.message.isHidden()
    clock[0]=20
    missing()
    clock[0]=30.1
    missing()
    assert not w.face_loss_holding and w.absence_active and w.dwell.active is None
    w.close()
