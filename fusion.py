"""Head-dominant constant-velocity Kalman fusion with optional eye updates."""
import time
import cv2
import numpy as np
from eye_tracker import paths
from eye_tracker.vision.backends import create_backend
from eye_tracker.vision.backends.face_geometry import load_face_geometry
from eye_tracker.vision.backends.facemesh_backend import PoseEstimator, camera_matrix, pose_from_rotation
from reconstruction import Reconstructor, angles

VERSION = 'head-primary-kalman-1'


def direction(angular):
    yaw, pitch = np.radians(angular)
    return np.array([np.sin(yaw)*np.cos(pitch), np.sin(pitch), -np.cos(yaw)*np.cos(pitch)])


class DirectionFilter:
    """State: yaw, pitch, yaw velocity, pitch velocity (degrees and seconds).

    Face R=4 deg², eye R>=36 deg²: face has >=9x measurement precision.
    No face measurement => no output, never treat prediction as observed gaze.
    """
    def __init__(self):
        self.state = None
        self.last_time = None
        self.covariance = np.eye(4)*25
        self.eye_used = False

    def update(self, head, timestamp, eye=None, confidence=1.0):
        self.eye_used = False
        if head is None:
            if self.last_time is not None and timestamp-self.last_time > .7:
                self.state = None
            return None
        head = np.asarray(head, dtype=float)
        if not np.isfinite(head).all():
            return None
        if self.state is None or self.last_time is None or not 0 < timestamp-self.last_time <= .7:
            self.state = np.array([*head,0.,0.])
            self.covariance = np.diag([4.,4.,100.,100.])
        else:
            dt = timestamp-self.last_time
            transition = np.eye(4)
            transition[0,2] = transition[1,3] = dt
            self.state = transition @ self.state
            self.covariance = transition @ self.covariance @ transition.T
            self.covariance += np.diag([2.,2.,100.,100.])*dt*15
        self.last_time = timestamp
        self.correct(head, 4.)
        if eye is not None:
            eye = np.asarray(eye, dtype=float)
            if (np.isfinite(eye).all() and np.linalg.norm(eye-head) <= 45 and confidence > 0):
                self.correct(eye, 36./max(.1,min(1.,confidence))**2)
                self.eye_used = True
        # Eye correction stays subordinate even after fast transitions / noisy history.
        self.state[:2] = np.clip(self.state[:2],head-12,head+12)
        return self.state[:2].copy()

    def correct(self, measurement, variance):
        h = np.array([[1.,0,0,0],[0,1.,0,0]])
        noise = np.eye(2)*variance
        innovation = measurement-h@self.state
        gain = np.linalg.solve(h@self.covariance@h.T+noise, h@self.covariance).T
        self.state += gain@innovation
        residual = np.eye(4)-gain@h
        self.covariance = residual@self.covariance@residual.T+gain@noise@gain.T


class FusionBackend:
    def __init__(self):
        geometry = load_face_geometry(paths.model_path('geometry_pipeline_metadata_landmarks.binarypb'))
        self.base = create_backend('facemesh')
        self.geometry = Reconstructor(geometry)
        self.fallback_pose = PoseEstimator(geometry)
        self.filter = DirectionFilter()
        self.monitor_packet = None
        self.last_reason = '초기화 중'

    def process(self, frame, timestamp):
        started = time.perf_counter()
        obs = self.base.process(frame,timestamp)
        self.monitor_packet = None
        landmarks = self.base.landmarks
        self.last_reason = '얼굴 추적 없음'
        if landmarks is None or not obs.face_present:
            obs.features, obs.quality = None, 0.
            self.filter.update(None,timestamp)
            return obs
        height,width = frame.shape[:2]
        points = landmarks[:,:2]*[width,height]
        try:
            result = self.geometry.estimate_head(points,width,height)
            source = 'RANSAC 얼굴 복원'
            if result is None:
                # The canonical mesh is generic; a checked ordinary PnP fit can
                # still give useful head pose when RANSAC's inlier ratio is low.
                pose = self.fallback_pose.estimate(points,width,height)
                if pose is not None:
                    rotation = cv2.Rodrigues(self.fallback_pose.rvec)[0]
                    tvec = self.fallback_pose.tvec
                    projected = cv2.projectPoints(self.geometry.object,self.fallback_pose.rvec,
                        tvec,camera_matrix(width,height),None)[0][:,0]
                    errors = np.linalg.norm(projected-points[self.geometry.ids],axis=1)
                    face_size = float(np.ptp(points[:468],axis=0).max())
                    if (rotation[2,2] > .15 and np.quantile(errors,.75) < max(3.,face_size*.04)):
                        result = rotation,tvec,float(np.median(errors))
                        source = '검증된 PnP 얼굴 복원'
            if result is None:
                self.last_reason = self.geometry.last_reason
                obs.features,obs.quality = None,0.
                self.filter.update(None,timestamp)
                return obs
            rotation,tvec,rms = result
            pose = pose_from_rotation(rotation,tvec)
            eyes, confidences = [], []
            if not obs.blink:
                camera = camera_matrix(width,height)
                for a,b,iris,upper,lower in ((33,133,468,159,145),(362,263,473,386,374)):
                    eye_width = np.linalg.norm(points[b]-points[a])
                    if eye_width <= 0 or np.linalg.norm(points[upper]-points[lower])/eye_width < .08:
                        continue
                    eye = self.geometry.estimate_eye(points,rotation,tvec,camera,a,b,iris)
                    if eye is not None:
                        eyes.append(angles(eye[1]))
                        confidences.append(min(1.,np.linalg.norm(points[b]-points[a])/20.))
            if len(eyes) == 2 and np.linalg.norm(eyes[0]-eyes[1]) > 25:
                eyes,confidences = [],[]
            eye_measurement = np.mean(eyes,axis=0) if eyes else None
            confidence = float(np.mean(confidences))*(1 if len(eyes)==2 else .5) if eyes else 0.
            fused = self.filter.update([pose.yaw,pose.pitch],timestamp,eye_measurement,confidence)
            obs.features = np.array([*fused,pose.roll,pose.tx,pose.ty,pose.tz])
            # Blink removes only the eye measurement; observed head remains usable.
            was_blink = bool(obs.blink)
            obs.blink = False
            obs.quality = .8 if source.startswith('검증') else 1.
            obs.head_yaw,obs.head_pitch = pose.yaw,pose.pitch
            used = len(eyes) if self.filter.eye_used else 0
            self.last_reason = f'{source} | 얼굴 중심 + 눈 {used}개 보조' + (' | 깜빡임: 얼굴만 사용' if was_blink else '')
            self.monitor_packet = {'rotation':rotation.copy(), 'translation':tvec.copy(),
                'head_angles':np.array([pose.yaw,pose.pitch,pose.roll]), 'fused_angles':fused,
                'eye_angles':eye_measurement if self.filter.eye_used else None,
                'eye_count':used,'rms':rms,'source':source,'timestamp':timestamp,
                'blink':was_blink}
        except (cv2.error,np.linalg.LinAlgError,ValueError) as exc:
            obs.features,obs.quality = None,0.
            self.filter.update(None,timestamp)
            self.last_reason = f'융합 복원 실패: {type(exc).__name__}'
        obs.inference_ms = (time.perf_counter()-started)*1000
        return obs

    def close(self):
        self.base.close()
