"""Atomic profile storage and conservative candidate promotion."""
import json
import uuid
from pathlib import Path

import numpy as np
from eye_tracker.gaze.model import GazeModel
from eye_tracker.types import monitor_at, virtual_bounds
from boundaries import BoundaryModel, fit_boundaries, KIND, SCHEMA


class MonitorDirectionModel:
    """Personal angular regions, independent of monitor pixel resolution."""
    n_features = 6
    nonlinear = (0,1)

    def __init__(self, regions):
        self.regions = regions

    def diagnose(self, features, monitors):
        if features is None:
            return {'monitor':None,'reason':'방향 측정 없음'}
        angles = np.asarray(features,dtype=float)[:2]
        if not np.isfinite(angles).all():
            return {'monitor':None,'reason':'방향 값 비정상'}
        scores = []
        for region in self.regions:
            if region['monitor'] not in [m.index for m in monitors]:
                continue
            delta = angles-np.asarray(region['mean'])
            distance = float(delta@np.linalg.solve(np.asarray(region['covariance']),delta))
            scores.append((distance,region['monitor']))
        if not scores:
            return {'monitor':None,'reason':'보정된 모니터 없음'}
        scores.sort()
        distance,index = scores[0]
        separation = scores[1][0]-distance if len(scores)>1 else 100.
        result = {'monitor':index,'distance':distance,'separation':separation,
                  'angles':angles.tolist(),'reason':'방향-모니터 연결 정상'}
        if distance > 16:
            result.update(monitor=None,reason='보정한 방향 범위 밖')
        elif separation < 4:
            result.update(monitor=None,reason='두 모니터 방향 경계: 판정 보류')
        return result

    def to_dict(self):
        return {'kind':'monitor-direction-v1','regions':self.regions}

    @classmethod
    def from_dict(cls,data):
        return cls(data['regions'])


def model_from_dict(data):
    return (BoundaryModel.from_dict(data) if data.get('kind')==KIND else
            MonitorDirectionModel.from_dict(data) if data.get('kind') == 'monitor-direction-v1'
            else GazeModel.from_dict(data))


def upgrade_direction_mapping(profile,monitors):
    if (not profile.get('model') or profile['model'].get('kind') in ('monitor-direction-v1',KIND) or
            not profile.get('sessions') or not profile.get('validation')):
        return profile
    old = model_from_dict(profile['model'])
    if old.n_features != 6:
        return profile
    candidate = fit_sessions(profile['sessions'],monitors)
    before = evaluate(old,profile['validation'],monitors)
    after = evaluate(candidate,profile['validation'],monitors)
    if not should_promote(before,after):
        return profile
    updated = dict(profile)
    updated['previous_mapping_model'] = profile['model']
    updated['model'] = candidate.to_dict()
    updated['mapping_upgrade'] = {'before':before,'after':after}
    return updated


def diagnose_monitor(model,features,monitors,sensitivity='normal'):
    if model is None:
        return {'monitor':None,'reason':'채택된 보정 모델 없음'}
    if features is None:
        return {'monitor':None,'reason':'방향 측정 없음'}
    if isinstance(model,BoundaryModel):
        return model.diagnose(features,monitors,sensitivity)
    if isinstance(model,MonitorDirectionModel):
        return model.diagnose(features,monitors)
    features = np.asarray(features)
    point = model.predict(features)
    if model.looks_away(features,monitors=monitors):
        return {'monitor':None,'reason':'기존 좌표 모델: 보정 범위 밖','point':point.tolist()}
    m = monitor_at(monitors,*point)
    if m is None:
        return {'monitor':None,'reason':'기존 좌표 모델: 화면 바깥 예측','point':point.tolist()}
    r = m.rect
    margin = min(r.w,r.h)*.06
    accepted = r.x+margin <= point[0] < r.right-margin and r.y+margin <= point[1] < r.bottom-margin
    return {'monitor':m.index if accepted else None,
            'reason':'기존 좌표 모델: 화면 연결 정상' if accepted else '기존 좌표 모델: 가장자리 보류',
            'point':point.tolist()}


def predict_monitor(model, features, monitors):
    return diagnose_monitor(model,features,monitors)['monitor']


def evaluate(model, sessions, monitors):
    # Equal weight per session and monitor, never by the number of camera frames.
    per_monitor,coverage = {},{}
    for monitor in monitors:
        scores,decisions = [],[]
        for rows in sessions:
            subset = [r for r in rows if r['expected'] == monitor.index]
            if subset:
                results = [diagnose_monitor(model,r['features'],monitors) for r in subset]
                scores.append(sum((r.get('region_monitor') if isinstance(model,BoundaryModel)
                                   else r['monitor'])==monitor.index for r in results)/len(subset))
                decisions.append(sum(r['monitor'] is not None for r in results)/len(subset))
        if not scores:
            raise ValueError('검증에 모든 모니터가 포함되어야 합니다.')
        per_monitor[str(monitor.index+1)] = float(np.mean(scores))
        coverage[str(monitor.index+1)] = float(np.mean(decisions))
    return {'accuracy': float(np.mean(list(per_monitor.values()))),
            'per_monitor': per_monitor,'decision_coverage':float(np.mean(list(coverage.values()))),
            'per_monitor_decision_coverage':coverage}


def should_promote(old, new):
    if old is None:
        return (new['accuracy'] >= .85 and min(new['per_monitor'].values()) >= .70)
    return (new['accuracy'] > old['accuracy'] + .005 and
            all(score >= old['per_monitor'][key] - .02
                for key, score in new['per_monitor'].items()))


def should_adopt_boundary(current,candidate,old,new):
    """One-time schema upgrade may tie accuracy, but must preserve it and have usable cores."""
    if current is None or old is None or not isinstance(candidate,BoundaryModel) or isinstance(current,BoundaryModel):
        return False
    return (new['accuracy']>=.85 and min(new['per_monitor'].values())>=.70 and
            new.get('decision_coverage',0)>=.70 and
            min(new.get('per_monitor_decision_coverage',{'all':0}).values())>=.70 and
            (old is None or (new['accuracy']>=old['accuracy']-1e-9 and
             all(v>=old['per_monitor'][k]-.02 for k,v in new['per_monitor'].items()))))


def fit_sessions(sessions, monitors):
    x, y, weights = [], [], []
    for session in sessions:
        count = len(session['samples'])
        if count == 0:
            raise ValueError('빈 보정 세션입니다.')
        x.extend(session['samples'])
        y.extend(session['targets'])
        weights.extend([1 / count] * count)
    # Keep regularization comparable as sessions accumulate.
    weights = np.asarray(weights) * (len(x) / len(sessions))
    count = len(x[0])
    if count not in (6, 8, 12) or any(len(row) != count for row in x):
        raise ValueError('서로 다른 추정 방식의 보정 표본은 섞을 수 없습니다.')
    if count == 6:
        if any(s.get('boundary_schema')==SCHEMA for s in sessions):
            return fit_boundaries(sessions,monitors)
        features,targets = np.asarray(x),np.asarray(y)
        labels = [monitor_at(monitors,*point) for point in targets]
        regions = []
        for monitor in monitors:
            mask = np.array([label is not None and label.index == monitor.index for label in labels])
            if mask.sum() < 3:
                raise ValueError(f'{monitor.index+1}번 모니터 방향 표본 부족')
            angles = features[mask,:2]
            w = weights[mask]
            mean = np.average(angles,axis=0,weights=w)
            delta = angles-mean
            covariance = (delta.T*w)@delta/w.sum()+np.eye(2)*9.
            regions.append({'monitor':monitor.index,'mean':mean.tolist(),
                            'covariance':covariance.tolist()})
        return MonitorDirectionModel(regions)
    nonlinear = ((0,1) if count == 6 else
                 (0, 1, 6, 7) if count == 8 else (0, 1, 6, 7, 8, 9, 10, 11))
    model = GazeModel(degree=2, nonlinear=nonlinear)
    model.fit(np.asarray(x), np.asarray(y), weights=weights,
              bounds=virtual_bounds(monitors), regions=[m.rect for m in monitors])
    return model


class ProfileStore:
    def __init__(self, root):
        self.root = Path(root)

    def list(self):
        self.root.mkdir(parents=True, exist_ok=True)
        result = []
        for path in sorted(self.root.glob('*.json')):
            try:
                p = json.loads(path.read_text(encoding='utf-8'))
                result.append((path.stem, p['name']))
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return result

    def create(self, name):
        key = uuid.uuid4().hex
        self.save(key, {'name': name, 'context': None, 'sessions': [],
                        'validation': [], 'model': None, 'attempts': 0})
        return key

    def load(self, key):
        return json.loads((self.root / f'{key}.json').read_text(encoding='utf-8'))

    def save(self, key, profile):
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / f'{key}.json'
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(profile, ensure_ascii=False), encoding='utf-8')
        temporary.replace(path)
