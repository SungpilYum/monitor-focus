import numpy as np
from fusion import DirectionFilter, FusionBackend
from test_reconstruction import scene
from eye_tracker.types import Observation


def test_face_is_primary_eye_is_secondary_and_missing_eye_decays():
    f = DirectionFilter()
    for i in range(60):
        result = f.update([0,0],i/15,eye=[30,0])
    assert 0 < result[0] < 5
    assert f.eye_used
    for i in range(60,90):
        result = f.update([0,0],i/15)
    assert abs(result[0]) < .1
    assert not f.eye_used


def test_face_loss_never_returns_predicted_gaze_and_reacquisition_resets():
    f = DirectionFilter()
    f.update([0,0],1)
    assert f.update(None,1.1) is None
    assert f.update(None,2) is None
    np.testing.assert_allclose(f.update([40,10],2.1),[40,10])
    assert f.update([40,10],2.2,eye=[-70,80]) is not None
    assert not f.eye_used


def test_filter_reduces_noise_and_tracks_head_turn():
    rng = np.random.default_rng(4)
    f = DirectionFilter()
    raw = rng.normal(0,2,(150,2))
    filtered = np.array([f.update(row,i/15) for i,row in enumerate(raw)])
    assert filtered[30:,0].std() < raw[30:,0].std()
    for i in range(150,160):
        result = f.update([35,0],i/15)
    assert abs(result[0]-35) < 2


def backend_with_scene(monkeypatch, missing_eyes=0, blink=False):
    import fusion
    _,points,_,_ = scene((.05,.2,0),.1)
    if missing_eyes >= 1:
        points[473:478] = np.nan
    if missing_eyes >= 2:
        points[468:473] = np.nan
    class Base:
        landmarks = points/[640,480]
        def process(self,frame,timestamp):
            return Observation(timestamp=timestamp,face_count=1,features=None,quality=0,blink=blink)
        def close(self): pass
    monkeypatch.setattr(fusion,'create_backend',lambda _:Base())
    return FusionBackend()


def test_face_only_works_when_both_irises_are_missing(monkeypatch):
    backend = backend_with_scene(monkeypatch,2)
    obs = backend.process(np.zeros((480,640,3),np.uint8),1.)
    assert obs.usable and len(obs.features) == 6
    assert backend.monitor_packet['eye_count'] == 0
    assert '얼굴 중심' in backend.last_reason


def test_one_eye_and_blink_do_not_reject_head_measurement(monkeypatch):
    backend = backend_with_scene(monkeypatch,1)
    obs = backend.process(np.zeros((480,640,3),np.uint8),1.)
    assert obs.usable
    assert backend.monitor_packet['eye_count'] == 1
    backend = backend_with_scene(monkeypatch,0,blink=True)
    obs = backend.process(np.zeros((480,640,3),np.uint8),2.)
    assert obs.usable and not obs.blink
    assert backend.monitor_packet['eye_count'] == 0
    assert backend.monitor_packet['blink']


def test_live_monitor_toggle_releases_image_and_renders_3d(tmp_path,monkeypatch):
    import monitor_focus
    from PySide6.QtWidgets import QApplication
    from live_monitor import preview_image
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    backend = backend_with_scene(monkeypatch)
    frame = np.zeros((480,640,3),np.uint8)
    backend.process(frame,1.)
    packet = {'pose':backend.monitor_packet,'image':preview_image(frame,backend.monitor_packet)}
    w.update_monitor(packet)
    assert w.live_monitor.image is None
    w.monitor_enabled.setChecked(True)
    w.update_monitor(packet)
    assert w.live_monitor.image is not None
    assert not w.live_monitor.grab().isNull()
    w.monitor_enabled.setChecked(False)
    assert w.live_monitor.image is None and w.live_monitor.packet is None
    w.close()


def test_six_feature_profile_learns_head_only_and_roundtrips():
    from profiles import fit_sessions, evaluate, model_from_dict
    from eye_tracker.gaze.model import GazeModel
    from eye_tracker.types import Monitor, Rect
    monitors = [Monitor(0,'A',Rect(0,0,1000,1000)),Monitor(1,'B',Rect(1000,0,1000,1000))]
    rng = np.random.default_rng(10)
    samples,targets,rows = [],[],[]
    for index in range(2):
        for _ in range(40):
            features = rng.normal(0,.01,6)+np.array([index*40-20,0,0,0,0,60])
            samples.append(features.tolist())
            targets.append([500+1000*index,500])
        rows.append({'expected':index,'features':[index*40-20,0,0,0,0,60]})
    model = fit_sessions([{'samples':samples,'targets':targets}],monitors)
    assert model.n_features == 6 and model.nonlinear == (0,1)
    restored = model_from_dict(model.to_dict())
    assert evaluate(restored,[rows],monitors)['accuracy'] == 1.
