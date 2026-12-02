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


def test_border_grows_from_all_corners_and_meets_at_edge_centers():
    app = QApplication.instance() or QApplication([])
    view = FocusIndicator()
    view.configure('#8ce5c5',420,5,.5,True,'outline','#ff4545')
    monitor = Monitor(0,'A',Rect(-1000,-800,1000,800))
    view.display(monitor,True,0,.2)
    assert view.geometry().x()==-1000 and view.geometry().y()==-800
    assert len(view.segments())==8
    short = view.segments()[0]
    assert short[0]==(14,14) and short[1][0]<500
    assert not view.mask().contains(view.rect().center())
    view.display(monitor,True,1,1.)
    assert view.segments()[0][1]==(500,14)
    assert view.segments()[1][1]==(500,786)
    assert not view.grab().isNull()
    view.close()


def test_loss_shakes_entire_frame_and_reaches_warning_color_before_expiry():
    app = QApplication.instance() or QApplication([])
    view = FocusIndicator()
    view.configure('#00ff00',420,5,.5,True,'outline','#ff0000')
    monitor = Monitor(0,'A',Rect(0,0,1000,800))
    view.display(monitor,True,0,1.)
    view.display(monitor,False,1,1.,10,True)
    view.display(monitor,False,6,1.,10,True)
    color = view.display_color()
    assert 0<color.red()<255 and 0<color.green()<255
    assert view.feedback.shaking and view.shake_offset()!=(0.,0.)
    view.display(monitor,False,10.5,1.,10,True)
    assert view.display_color().name()=='#ff0000' and view.isVisible()
    view.display(monitor,True,10.6,1.)
    assert view.display_color().name()=='#00ff00' and view.shake_offset()==(0.,0.)
    view.configure('#00ff00',420,5,.5,False,'bottom')
    view.display(monitor,True,10.7,1.)
    assert view.y()==758 and view.width()==436 and view.mask().isEmpty()
    view.close()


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
    w.indicator_mode.setCurrentIndex(w.indicator_mode.findData('bottom'))
    w.indicator_warning_color = '#ff8800'
    w.indicator_settings_changed()
    saved = json.loads((tmp_path/'settings.json').read_text())
    assert saved['indicator_width']==450 and saved['indicator_color']=='#aabbcc'
    assert saved['indicator_mode']=='bottom' and saved['indicator_warning_color']=='#ff8800'
    assert w.indicator_width.isEnabled()
    w.indicator_mode.setCurrentIndex(w.indicator_mode.findData('outline'))
    assert not w.indicator_width.isEnabled()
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
