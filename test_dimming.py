import pytest
from dimming import FocusDepth, OpacityFader, exponential_depth


def test_absence_requires_continuous_no_face_and_ignores_unknown_frames():
    from dimming import FaceAbsence
    absence = FaceAbsence()
    assert not absence.update(False,0,5)
    assert not absence.update(False,4.9,5)
    assert absence.update(False,5,5)
    assert not absence.update(True,5.1,5)
    assert not absence.update(False,6,5)
    assert not absence.update(None,10,5)
    assert not absence.update(False,11,5)
    assert not absence.update(False,15,5)


def test_no_face_dims_every_screen_and_return_brightens_all(tmp_path,monkeypatch):
    import monitor_focus
    from PySide6.QtWidgets import QApplication
    from eye_tracker.types import Observation
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    clock = [100.]
    monkeypatch.setattr(monitor_focus.time,'monotonic',lambda:clock[0])
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    w.enabled.setChecked(True)
    def observe(face_count,blind=False):
        w.observe(Observation(timestamp=clock[0],face_count=face_count,blind=blind))
    observe(0)
    clock[0] = 104.9
    observe(0)
    assert not w.absence_active
    clock[0] = 105.1
    observe(0)
    assert w.absence_active
    assert all(o.fader.target == w.strength.value()/100 for o in w.overlays)
    for overlay in w.overlays:
        overlay.animate(.2,w.strength.value()/100,w.fade_time.value())
    assert all(o.fader.current > 0 for o in w.overlays)
    clock[0] = 105.2
    observe(1)  # Face detected even though gaze features are unavailable.
    assert not w.absence_active
    assert all(o.fader.target == 0 for o in w.overlays)
    for overlay in w.overlays:
        overlay.animate(1.,w.strength.value()/100,w.fade_time.value())
    assert all(not o.isVisible() for o in w.overlays)
    clock[0] = 110
    observe(0)
    clock[0] = 116
    observe(0,blind=True)  # Obscured camera is unknown, not a confirmed absence.
    assert not w.absence_active
    w.close()


def test_long_focus_progressively_darkens_and_is_capped():
    depth = FocusDepth()
    assert depth.update(None,0,30) == 0
    assert depth.update(0,1,30) == 0
    assert depth.update(0,16,30) == pytest.approx(exponential_depth(.5))
    assert depth.update(0,31,30) == 1.
    assert depth.update(0,100,30) == 1.


def test_scanning_resets_depth_and_short_gap_does_not_add_focus_time():
    depth = FocusDepth()
    depth.update(0,0,30)
    before = depth.update(0,10,30)
    assert depth.update(0,10.2,30,valid=False) == before
    assert depth.update(0,10.5,30) == before
    assert depth.update(0,11.5,30) > before
    assert depth.update(None,12,30) == 0
    assert depth.update(1,15,30) == 0


def test_exponential_curve_starts_at_zero_and_accelerates():
    values = [exponential_depth(i/4) for i in range(5)]
    assert values[0] == 0 and values[-1] == 1
    changes = [b-a for a,b in zip(values,values[1:])]
    assert all(a < b for a,b in zip(changes,changes[1:]))
    assert values[1] < .04 and values[2] < .13


def test_brightening_is_twice_as_fast_for_same_opacity_difference():
    fader = OpacityFader()
    fader.set_target(.6)
    assert fader.step(.4,.6,1.6) == pytest.approx(.6*exponential_depth(.25))
    assert fader.step(1.2,.6,1.6) == pytest.approx(.6)
    fader.set_target(0)
    assert fader.step(.2,.6,1.6) == pytest.approx(.45)
    assert fader.step(.6,.6,1.6) == pytest.approx(0,abs=1e-9)


def test_direction_reversal_continues_from_current_opacity():
    fader = OpacityFader()
    fader.set_target(.6)
    fader.step(.4,.6,1.6)
    fader.set_target(0)
    before = .6*exponential_depth(.25)
    assert fader.current == pytest.approx(before)
    assert fader.step(.01,.6,1.6) == pytest.approx(before-.0075)
    fader.set_target(.3)
    current = fader.current
    assert current < fader.step(.1,.6,1.6) < .3
    fader.set_target(0,immediate=True)
    assert fader.current == fader.target == 0


def test_partial_dimming_accelerates_and_restores_in_half_the_transition_time():
    fader = OpacityFader()
    fader.set_target(.3)
    values = [0.]+[fader.step(.2,.6,1.6) for _ in range(4)]
    increases = [b-a for a,b in zip(values,values[1:])]
    assert all(a < b for a,b in zip(increases,increases[1:]))
    assert values[-1] == pytest.approx(.3)
    fader.set_target(0)
    assert fader.step(.2,.6,1.6) == pytest.approx(.15)
    assert fader.step(.2,.6,1.6) == pytest.approx(0)


def test_overlay_fades_and_disappears_only_after_recovery(tmp_path,monkeypatch):
    import monitor_focus
    from PySide6.QtWidgets import QApplication
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    if len(w.overlays) < 2:
        w.close()
        pytest.skip('Requires two physical/virtual displays for the overlay integration check')
    w.apply_dimming(0,now=1)
    w.apply_dimming(0,now=16)
    overlay = w.overlays[-1]
    overlay.animate(.2,.6,1.6)
    before = overlay.fader.current
    assert 0 < before < .6
    w.apply_dimming(None,now=2)
    assert overlay.isVisible() and overlay.fader.current == before
    overlay.animate(.05,.6,1.6)
    assert 0 < overlay.fader.current < before
    overlay.animate(1.,.6,1.6)
    assert not overlay.isVisible()
    w.close()
