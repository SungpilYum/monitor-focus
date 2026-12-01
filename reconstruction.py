"""Experimental monocular canonical-face / spherical-eye reconstruction.

Camera intrinsics and eye anatomy are approximations, not measured anatomy.
Optical axes require user calibration to map to visual targets.
"""
import math
import time

import cv2
import numpy as np
from eye_tracker import paths
from eye_tracker.vision.backends import create_backend
from eye_tracker.vision.backends.face_geometry import load_face_geometry
from eye_tracker.vision.backends.facemesh_backend import camera_matrix, pose_from_rotation

VERSION = 'canonical-pnp-sphere-1'


def angles(direction):
    x, y, z = direction
    return np.degrees([math.atan2(x, -z), math.atan2(y, math.hypot(x, z))])


def intersect_eye(pixel, center, radius, camera):
    ray = np.linalg.solve(camera, np.array([*pixel, 1.0]))
    ray /= np.linalg.norm(ray)
    along = float(ray @ center)
    discriminant = along**2 - float(center @ center) + radius**2
    if discriminant <= 0 or along <= 0:
        return None
    depth = along - math.sqrt(discriminant)
    if depth <= 0:
        return None
    return (depth * ray - center) / radius


class Reconstructor:
    def __init__(self, geometry):
        self.last_reason = ''
        self.vertices = geometry.vertices * (1., -1., -1.)
        self.ids = np.asarray(geometry.basis_ids, dtype=int)
        self.object = np.ascontiguousarray(self.vertices[self.ids], dtype=np.float64)

    def reject(self, reason):
        self.last_reason = reason
        return None

    def estimate_head(self, points, width, height):
        if points.shape != (478, 2) or not np.isfinite(points[:468]).all():
            return self.reject('랜드마크 누락·비정상 값')
        camera = camera_matrix(width, height)
        image = np.ascontiguousarray(points[self.ids], dtype=np.float64)
        # RANSAC rejects misplaced rigid landmarks; LM refines only those inliers.
        threshold = max(2.0, float(np.ptp(points[:468], axis=0).max()) * .025)
        ok, rvec, tvec, inliers = cv2.solvePnPRansac(
            self.object, image, camera, None, iterationsCount=80,
            reprojectionError=threshold, confidence=.99, flags=cv2.SOLVEPNP_EPNP)
        if not ok or inliers is None or len(inliers) < max(8, int(len(self.ids)*.65)):
            return self.reject('얼굴 3D 정합점 부족')
        idx = inliers.ravel()
        rvec, tvec = cv2.solvePnPRefineLM(self.object[idx], image[idx], camera, None, rvec, tvec)
        rotation = cv2.Rodrigues(rvec)[0]
        if tvec[2, 0] <= 0 or rotation[2, 2] <= .15:
            return self.reject('얼굴 자세 복원 불안정')
        projected = cv2.projectPoints(self.object[idx], rvec, tvec, camera, None)[0][:,0]
        rms = float(np.sqrt(np.mean(np.sum((projected-image[idx])**2, axis=1))))
        if not np.isfinite(rms) or rms > threshold:
            return self.reject('얼굴 재투영 오차 초과')
        self.last_reason = '얼굴 자세 정상'
        return rotation, tvec, rms

    def estimate_eye(self, points, rotation, tvec, camera, a, b, iris):
        if not np.isfinite(points[[a,b,iris]]).all() or np.linalg.norm(points[b]-points[a]) < 8:
            return None
        eye_width = np.linalg.norm(self.vertices[b]-self.vertices[a])
        radius = eye_width * .45
        center = (self.vertices[a]+self.vertices[b])/2 + np.array([0,0,radius*.65])
        normal = intersect_eye(points[iris], rotation @ center + tvec.ravel(), radius, camera)
        if normal is None or (rotation.T @ normal)[2] >= -.25:
            return None
        return rotation.T @ normal, normal

    def reconstruct(self, points, width, height):
        if points.shape != (478, 2) or not np.isfinite(points).all():
            return self.reject('랜드마크 누락·비정상 값')
        result = self.estimate_head(points, width, height)
        if result is None:
            return None
        rotation, tvec, rms = result
        camera = camera_matrix(width, height)
        local, world = [], []
        for eye, (a, b, iris) in enumerate(((33,133,468), (362,263,473)), 1):
            if np.linalg.norm(points[b]-points[a]) < 8:
                return self.reject(f'{eye}번 눈 영상 크기 부족')
            eye_width = np.linalg.norm(self.vertices[b]-self.vertices[a])
            radius = eye_width * .45
            center = (self.vertices[a]+self.vertices[b])/2 + np.array([0,0,radius*.65])
            camera_center = rotation @ center + tvec.ravel()
            normal = intersect_eye(points[iris], camera_center, radius, camera)
            if normal is None:
                return self.reject(f'{eye}번 눈 홍채 광선·안구 교점 없음')
            head_normal = rotation.T @ normal
            if head_normal[2] >= -.25:
                return self.reject(f'{eye}번 눈 상대 방향 복원 불안정')
            local.append(angles(head_normal))
            world.append(normal)
        if np.linalg.norm(local[0]-local[1]) > 25:
            return self.reject('좌우 눈 방향 불일치')
        pose = pose_from_rotation(rotation, tvec)
        combined = angles(np.mean(world, axis=0))
        features = np.array([pose.yaw, pose.pitch, pose.roll, pose.tx, pose.ty, pose.tz,
                             *local[0], *local[1], *combined])
        self.last_reason = '3D 복원 정상'
        return features, rms


class ReconstructionBackend:
    def __init__(self):
        self.last_reason = '초기화 중'
        self.base = create_backend('facemesh')
        self.geometry = Reconstructor(load_face_geometry(
            paths.model_path('geometry_pipeline_metadata_landmarks.binarypb')))

    def process(self, frame, timestamp):
        started = time.perf_counter()
        obs = self.base.process(frame, timestamp)
        self.last_reason = ('깜빡임' if obs.blink else
                            '얼굴 미검출' if not obs.face_present else '얼굴·눈 특징 품질 부족')
        # Preserve blink reporting, but never synthesize gaze from closed eyes.
        if obs.usable:
            points = self.base.landmarks
            result = None
            if points is not None:
                height, width = frame.shape[:2]
                try:
                    result = self.geometry.reconstruct(points[:, :2] * [width,height], width,height)
                    self.last_reason = self.geometry.last_reason
                except (cv2.error, np.linalg.LinAlgError) as exc:
                    self.last_reason = f'복원 연산 실패: {type(exc).__name__}'
            if result is None:
                obs.features, obs.quality = None, 0.0
            else:
                obs.features, _ = result
                obs.head_yaw, obs.head_pitch = obs.features[:2]
        else:
            obs.features = None  # Never leak legacy 8-D features into this profile.
        landmarks = self.base.landmarks
        if landmarks is not None:
            width, height = frame.shape[1], frame.shape[0]
            pixels = landmarks[:, :2] * [width, height]
            sizes = [np.linalg.norm(pixels[b]-pixels[a]) for a,b in ((33,133),(362,263))]
            self.last_reason += f' | 눈 너비 {sizes[0]:.1f}/{sizes[1]:.1f}px (최소 8px)'
        obs.inference_ms = (time.perf_counter()-started)*1000
        return obs

    def close(self):
        self.base.close()
