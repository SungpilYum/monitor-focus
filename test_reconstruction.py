import cv2
import numpy as np
from eye_tracker import paths
from eye_tracker.vision.backends.face_geometry import load_face_geometry
from eye_tracker.vision.backends.facemesh_backend import camera_matrix
from reconstruction import Reconstructor, angles, intersect_eye


def scene(rotation=(0,0,0), eye_yaw=0):
    geometry = load_face_geometry(paths.model_path('geometry_pipeline_metadata_landmarks.binarypb'))
    recon = Reconstructor(geometry)
    rvec = np.asarray(rotation, dtype=float)
    rotation = cv2.Rodrigues(rvec)[0]
    tvec = np.array([0.,0.,60.])
    points = np.zeros((478,2))
    points[:468] = cv2.projectPoints(recon.vertices, rvec,tvec,camera_matrix(640,480),None)[0][:,0]
    normal = np.array([np.sin(eye_yaw),0,-np.cos(eye_yaw)])
    for a,b,iris in ((33,133,468),(362,263,473)):
        radius = np.linalg.norm(recon.vertices[b]-recon.vertices[a])*.45
        center = (recon.vertices[a]+recon.vertices[b])/2 + [0,0,radius*.65]
        surface = center + radius*normal
        points[iris] = cv2.projectPoints(surface.reshape(1,3),rvec,tvec,
                                        camera_matrix(640,480),None)[0][0,0]
    return recon, points, normal, rotation


def test_reconstruct_head_and_separate_eye_rotation():
    for rotation in ((0,0,0),(.15,.3,-.1)):
        recon, points, normal, matrix = scene(rotation, .15)
        features, rms = recon.reconstruct(points,640,480)
        assert rms < .01
        np.testing.assert_allclose(features[6:8],angles(normal),atol=.01)
        np.testing.assert_allclose(features[8:10],angles(normal),atol=.01)
        np.testing.assert_allclose(features[10:12],angles(matrix @ normal),atol=.01)
        assert len(features) == 12


def test_robust_fit_rejects_sparse_landmark_outliers():
    recon, points, _, _ = scene((.1,.2,0))
    points[recon.ids[:3]] += [60,-50]
    result = recon.reconstruct(points,640,480)
    assert result is not None
    assert result[1] < .1


def test_impossible_iris_and_invalid_landmarks_are_rejected():
    recon, points, _, _ = scene()
    points[468] = [0,0]
    assert recon.reconstruct(points,640,480) is None
    assert '교점 없음' in recon.last_reason
    points[2] = np.nan
    assert recon.reconstruct(points,640,480) is None
    assert '비정상' in recon.last_reason
    assert intersect_eye([0,0],np.array([0,0,60]),1,camera_matrix(640,480)) is None


def test_new_features_train_and_legacy_dimensions_cannot_mix():
    import pytest
    from profiles import fit_sessions
    from eye_tracker.types import Monitor, Rect
    samples, targets = [], []
    for yaw in np.linspace(-.2,.2,15):
        recon, points, _, _ = scene((0,float(yaw),0), float(yaw)/2)
        result = recon.reconstruct(points,640,480)
        assert result is not None
        samples.append(result[0].tolist())
        targets.append([500+float(yaw)*1000,500])
    session = {'samples':samples,'targets':targets}
    monitors = [Monitor(0,'A',Rect(0,0,1000,1000))]
    model = fit_sessions([session],monitors)
    assert model.n_features == 12
    assert np.isfinite(model.predict(np.asarray(samples[0]))).all()
    with pytest.raises(ValueError,match='섞을 수 없습니다'):
        fit_sessions([session,{'samples':[[0]*8],'targets':[[500,500]]}],monitors)
