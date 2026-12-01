import numpy as np
from profiles import fit_sessions, predict_monitor, diagnose_monitor, model_from_dict, MonitorDirectionModel
from eye_tracker.types import Monitor,Rect


def trained_model():
    monitors = [Monitor(0,'A',Rect(0,0,1000,1000)),
                Monitor(1,'B',Rect(-1000,0,1000,1000)),
                Monitor(2,'C',Rect(1000,0,500,1500))]
    rng = np.random.default_rng(2)
    samples,targets = [],[]
    for yaw,pitch,index in ((15,7,0),(43,1,1),(-15,6,2)):
        for _ in range(60):
            samples.append([yaw+rng.normal(0,2),pitch+rng.normal(0,1),0,0,0,60])
            targets.append(monitors[index].rect.center)
    return fit_sessions([{'samples':samples,'targets':targets}],monitors),monitors


def test_direction_maps_directly_to_monitor_despite_pixel_layout_and_head_position():
    model,monitors = trained_model()
    assert isinstance(model,MonitorDirectionModel)
    for yaw,pitch,index in ((15,7,0),(43,1,1),(-15,6,2)):
        for dy in (-4,0,4):
            assert predict_monitor(model,[yaw,pitch+dy,0,10,-10,90],monitors) == index
    restored = model_from_dict(model.to_dict())
    assert predict_monitor(restored,[43,1,0,0,0,60],monitors) == 1


def test_unseen_direction_and_ambiguous_monitor_boundary_are_rejected():
    model,monitors = trained_model()
    assert diagnose_monitor(model,[100,60,0,0,0,60],monitors)['monitor'] is None
    overlapping = MonitorDirectionModel([
        {'monitor':0,'mean':[0,0],'covariance':[[9,0],[0,9]]},
        {'monitor':1,'mean':[1,0],'covariance':[[9,0],[0,9]]}])
    result = diagnose_monitor(overlapping,[.5,0,0,0,0,60],monitors)
    assert result['monitor'] is None and '경계' in result['reason']


def test_mapping_upgrade_requires_improvement_and_preserves_previous_model():
    from eye_tracker.gaze.model import GazeModel
    from profiles import upgrade_direction_mapping
    monitors = [Monitor(0,'A',Rect(0,0,1000,1000)),Monitor(1,'B',Rect(1000,0,1000,1000))]
    x,y = [],[]
    for i in range(2):
        for shift in np.linspace(-2,2,20):
            x.append([i*40-20+shift,0,0,0,0,60])
            y.append([500+i*1000,500])
    old = GazeModel(degree=1,nonlinear=(0,1))
    wrong_y = np.asarray(y).copy()
    wrong_y[:,0] = 2000-wrong_y[:,0]
    old.fit(np.asarray(x),wrong_y,bounds=Rect(0,0,2000,1000))
    profile = {'model':old.to_dict(),'sessions':[{'samples':x,'targets':y}],
               'validation':[[{'expected':i,'features':[i*40-20,0,0,0,0,60]} for i in range(2)]]}
    upgraded = upgrade_direction_mapping(profile,monitors)
    assert upgraded['model']['kind'] == 'monitor-direction-v1'
    assert upgraded['previous_mapping_model'] == profile['model']
    assert upgraded['mapping_upgrade']['after']['accuracy'] == 1.
    assert profile['model']['kind'] == 'ridge-poly'
    assert upgrade_direction_mapping(upgraded,monitors) is upgraded
