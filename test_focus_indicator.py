import json
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from focus_indicator import TrackingFeedback,FocusIndicator
from eye_tracker.types import Monitor,Rect


def test_indicator_tracks_actual_depth_ignores_brief_loss_and_shrinks():
    feedback = TrackingFeedback()
    assert feedback.update(True,0,0)==.08
    assert feedback.update(True,1,.8)==.8
    assert feedback.update(False,1.1,0)==.8
    assert feedback.update(False,1.3,0)==.8 and not feedback.shaking
    remaining = feedback.update(False,2.5,0)
    assert 0 < remaining < .8 and feedback.shaking
    assert feedback.update(False,5,0)==0


def test_recovery_stops_shake_and_recovers_without_jumping():
    feedback = TrackingFeedback()
    feedback.update(True,0,.8)
    feedback.update(False,1,0)
    low = feedback.update(False,3,0)
    recovered = feedback.update(True,3.1,.8)
    assert low < recovered < .8 and not feedback.shaking
    for n in range(10): feedback.update(True,3.2+n*.1,.8)
    assert abs(feedback.level-.8)<1e-6


def test_overlay_is_click_through_and_color_size_can_change():
    app = QApplication.instance() or QApplication([])
    view = FocusIndicator()
    assert view.windowFlags() & Qt.WindowType.WindowTransparentForInput
    assert view.windowFlags() & Qt.WindowType.WindowDoesNotAcceptFocus
    view.configure('#aabbcc',420,5,.5,False)
    view.display(Monitor(0,'A',Rect(-1000,0,1000,800)),True,0,.5)
    assert view.isVisible() and view.width()==436
    assert view.color=='#aabbcc' and view.thickness==5 and not view.shake_enabled
    assert not view.grab().isNull()
    view.clear()
    assert not view.isVisible()
    view.close()


def test_indicator_settings_persist_and_neon_waits_for_applied_dimming(tmp_path,monkeypatch):
    import monitor_focus
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    w.indicator_width.setValue(450)
    w.indicator_thickness.setValue(5)
    w.indicator_opacity.setValue(70)
    w.indicator_color = '#aabbcc'
    w.indicator_settings_changed()
    saved = json.loads((tmp_path/'settings.json').read_text())
    assert saved['indicator_width']==450 and saved['indicator_color']=='#aabbcc'
    w.dashboard.map.set_preview(0,1,True)
    assert not w.dashboard.map.dimming_started
    w.dashboard.map.set_dimming_started(True)
    assert w.dashboard.map.flash==1
    w.dashboard.map.animate(.1)
    assert w.dashboard.map.flash<1
    w.dashboard.map.set_preview(1,.1)
    assert not w.dashboard.map.dimming_started and w.dashboard.map.frame_progress==0
    w.close()


def test_neon_closes_only_after_another_screen_is_actually_dimmed(tmp_path,monkeypatch):
    import monitor_focus
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    if len(w.overlays)<2:
        w.close()
        pytest.skip('Actual overlay integration requires two screens')
    w.enabled.setChecked(True)
    w.dashboard.map.set_preview(0,1,True)
    w.apply_dimming(0,now=1)
    w.animate_dimming()
    assert not w.dashboard.map.dimming_started
    w.apply_dimming(0,now=16)
    for index,overlay in enumerate(w.overlays):
        if index!=0: overlay.animate(.15,w.strength.value()/100,w.fade_time.value())
    w.animate_dimming()
    assert w.dashboard.map.dimming_started
    w.close()
