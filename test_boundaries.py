import numpy as np
import pytest
from boundaries import (BoundaryModel, BoundaryFocus, SCHEMA, fit_boundaries,
                        edge_geometry)
from eye_tracker.types import Monitor,Rect,Observation
from profiles import model_from_dict,fit_sessions,evaluate,should_adopt_boundary


def boundary_data(noise=.12):
    monitors = [Monitor(0,'A',Rect(0,0,1000,1000)),
                Monitor(1,'B',Rect(1000,0,1000,1000))]
    rng = np.random.default_rng(42)
    samples,targets = [],[]
    for monitor in monitors:
        for u in (.03,.5,.97):
            for v in (.03,.5,.97):
                center = np.array([monitor.index*30+(u-.5)*20,(v-.5)*16])
                for _ in range(24):
                    angle = center+rng.normal(0,noise,2)
                    samples.append([*angle,0,0,0,60])
                    targets.append(monitor.rect.denormalize(u,v))
    return {'samples':samples,'targets':targets,'boundary_schema':SCHEMA},monitors


def test_boundary_interior_edges_and_between_screens_roundtrip():
    session,monitors = boundary_data()
    model = fit_sessions([session],monitors)
    assert isinstance(model,BoundaryModel)
    for x,index in ((0,0),(30,1)):
        assert model.diagnose([x,0,0,0,0,60],monitors)['monitor']==index
    r = model.regions[0]
    corner = r['polygon'][0]
    edge = model.diagnose([*corner,0,0,0,60],monitors)
    assert edge['monitor'] is None and edge['zone']=='boundary'
    gap = model.diagnose([15,0,0,0,0,60],monitors)
    assert gap['monitor'] is None and gap['zone']=='between'
    restored = model_from_dict(model.to_dict())
    assert restored.diagnose([30,0,0,0,0,60],monitors)['monitor']==1


def test_noise_is_within_target_only_and_sensitivity_changes_buffer_width():
    quiet,monitors = boundary_data(.02)
    noisy,_ = boundary_data(.5)
    quiet_model = fit_boundaries([quiet],monitors)
    model = fit_boundaries([noisy],monitors)
    assert np.mean(quiet_model.regions[0]['edge_noise']) < .2
    assert np.mean(model.regions[0]['edge_noise']) > .5
    points = [[x,y,0,0,0,60] for x in np.linspace(-9,9,25) for y in np.linspace(-7,7,25)]
    high = sum(model.diagnose(p,monitors,'high')['monitor']==0 for p in points)
    low = sum(model.diagnose(p,monitors,'low')['monitor']==0 for p in points)
    assert 0 < low < high


def test_incomplete_or_degenerate_boundary_calibration_is_rejected():
    session,monitors = boundary_data()
    with pytest.raises(ValueError,match='9점'):
        fit_boundaries([{**session,'samples':session['samples'][24:],
                         'targets':session['targets'][24:]}],monitors)
    bad = {**session,'samples':[[0,0,0,0,0,60]]*len(session['samples'])}
    with pytest.raises(ValueError,match='경계'):
        fit_boundaries([bad],monitors)


def test_legacy_samples_are_preserved_but_not_mistaken_for_boundary_measurements():
    session,monitors = boundary_data()
    old = {'samples':[[999,999,0,0,0,60]]*12,'targets':[[500,500]]*12}
    original = fit_boundaries([session],monitors).to_dict()
    assert fit_sessions([old,session],monitors).to_dict()==original


def test_focus_holds_through_edges_unknown_directions_and_short_false_switch():
    state = BoundaryFocus(seconds=.5,grace=.7)
    state.update(0,0)
    state.update(0,.3)
    assert state.update(0,.6)==0
    assert state.update(None,.7)==0
    assert state.update(None,20)==0
    assert state.update(1,20.1)==0
    assert state.update(0,20.2)==0
    assert state.update(1,21)==0
    assert state.update(1,21.1)==0
    assert state.update(1,21.21) is None
    assert state.update(1,21.5) is None
    assert state.update(1,21.8)==1


def test_unknown_time_does_not_complete_initial_acquisition():
    state = BoundaryFocus(seconds=1)
    state.update(0,0)
    state.update(0,.5)
    assert state.update(None,.6) is None
    assert state.update(None,2) is None
    assert state.update(0,2.1) is None
    assert state.update(0,2.7) is None
    assert state.update(0,3.2)==0


def test_schema_upgrade_can_preserve_accuracy_once_but_needs_decisive_coverage():
    session,monitors = boundary_data()
    model = fit_boundaries([session],monitors)
    rows = [{'expected':i,'features':[i*30,0,0,0,0,60]} for i in range(2)]
    score = evaluate(model,[rows],monitors)
    assert score['accuracy']==score['decision_coverage']==1.
    assert should_adopt_boundary(object(),model,score,score)
    assert not should_adopt_boundary(None,model,None,score)
    assert not should_adopt_boundary(model,model,score,score)
    assert not should_adopt_boundary(object(),model,score,{**score,'decision_coverage':.5})


def test_gui_holds_actual_darkness_at_boundary_and_absence_overrides(tmp_path,monkeypatch):
    import monitor_focus
    from PySide6.QtWidgets import QApplication
    from test_app_ui import FakeCamera
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    clock = [10.]
    monkeypatch.setattr(monitor_focus.time,'monotonic',lambda:clock[0])
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    w.face_loss_delay.setValue(0)  # Away-only behavior without the new locked-face grace.
    session,monitors = boundary_data()
    # Test with the actual desktop's monitor indices, using the first synthetic
    # angular region; model identity is independent of physical resolutions.
    w.model = fit_boundaries([session],monitors)
    w.enabled.setChecked(True)
    w.dwell = BoundaryFocus(seconds=.5)
    w.worker = FakeCamera()
    w.worker.start()
    def observe(angle,face=1):
        features = np.array([*angle,0,0,0,60]) if angle is not None else None
        w.observe(Observation(timestamp=clock[0],face_count=face,features=features,quality=1))
    observe([0,0])
    clock[0]=10.6
    observe([0,0])
    clock[0]=11.2
    observe([0,0])
    for o in w.overlays:
        o.animate(.2,.6,1.6)
    before = [o.fader.current for o in w.overlays]
    clock[0]=11.3
    observe([15,0])
    assert w.dimmed_active==0
    assert [o.fader.target for o in w.overlays]==before
    elapsed = w.focus_depth.elapsed
    clock[0]=15
    observe([15,0])
    assert w.focus_depth.elapsed==elapsed and w.dimmed_active==0
    clock[0]=15.1
    observe([0,0])
    assert w.focus_depth.elapsed==elapsed and w.dimmed_active==0
    clock[0]=15.2
    observe([0,0])
    assert w.focus_depth.elapsed>elapsed
    # Face absence takes priority over the sticky screen state.
    clock[0]=16
    observe(None,face=0)
    clock[0]=21.1
    observe(None,face=0)
    assert w.absence_active
    assert w.dwell.active is None
    w.worker = None
    w.close()


def test_nine_point_capture_metadata_and_same_accuracy_upgrade_are_saved(tmp_path,monkeypatch):
    import monitor_focus
    from PySide6.QtWidgets import QApplication,QMessageBox
    from test_app_ui import FakeCamera
    from profiles import MonitorDirectionModel
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    monkeypatch.setattr(QMessageBox,'information',lambda *args:None)
    monkeypatch.setattr(QMessageBox,'warning',lambda *args:(_ for _ in ()).throw(AssertionError(args[-1])))
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    w.worker = FakeCamera()
    w.worker.start()
    w.begin('calibrate')
    assert len(w.tasks)==len(w.monitors)*9
    session,monitors = boundary_data()
    model = fit_boundaries([session],monitors)
    w.samples,w.targets = session['samples'],session['targets']
    monkeypatch.setattr(monitor_focus,'fit_sessions',lambda *args:model)
    w.complete()
    assert w.pending['boundary_schema']==SCHEMA
    assert len(w.tasks)==len(w.monitors)*5
    assert w.mode=='candidate_validate'
    old = MonitorDirectionModel([
        {'monitor':0,'mean':[0,0],'covariance':[[10,0],[0,10]]}])
    w.model = old
    w.profile['model'] = old.to_dict()
    baseline = {'accuracy':1.,'per_monitor':{'1':1.},'decision_coverage':1.,
                'per_monitor_decision_coverage':{'1':1.}}
    monkeypatch.setattr(monitor_focus,'evaluate',lambda *args:baseline)
    w.rows = [{'expected':0,'features':[0,0,0,0,0,60]}]
    w.finish_candidate()
    saved = w.store.load(w.profile_select.currentData())
    assert saved['model']['kind']=='monitor-direction-boundary-v1'
    assert saved['sessions'][-1]['boundary_schema']==SCHEMA
    assert saved['previous_boundary_model']==old.to_dict()
    assert saved['last_result']['policy']=='boundary-upgrade-noninferior'
    assert isinstance(w.dwell,BoundaryFocus)
    assert w.transition_sensitivity.isEnabled()
    w.worker = None
    w.close()
