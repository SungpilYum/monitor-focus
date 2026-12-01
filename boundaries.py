"""Calibrated angular screen polygons, noise buffers and sticky focus state."""
import numpy as np
from eye_tracker.types import monitor_at

SCHEMA = 'nine-point-v1'
KIND = 'monitor-direction-boundary-v1'
BUFFER_SCALE = {'low':3.,'normal':2.,'high':1.25}


def convex_hull(points):
    points = sorted(set(map(tuple,np.asarray(points,dtype=float))))
    def cross(o,a,b):
        return (a[0]-o[0])*(b[1]-o[1])-(a[1]-o[1])*(b[0]-o[0])
    lower,upper = [],[]
    for sequence,chain in ((points,lower),(reversed(points),upper)):
        for p in sequence:
            while len(chain)>=2 and cross(chain[-2],chain[-1],p)<=1e-8:
                chain.pop()
            chain.append(p)
    return np.asarray(lower[:-1]+upper[:-1],dtype=float)


def edge_geometry(polygon):
    polygon = np.asarray(polygon,dtype=float)
    if polygon.ndim!=2 or polygon.shape[1]!=2 or len(polygon)<3 or not np.isfinite(polygon).all():
        raise ValueError('화면 경계를 구분할 수 없습니다. 모서리를 다시 보정해 주세요.')
    edges = np.roll(polygon,-1,axis=0)-polygon
    lengths = np.linalg.norm(edges,axis=1)
    if len(polygon)<3 or np.any(lengths<1e-6):
        raise ValueError('화면 경계를 구분할 수 없습니다. 모서리를 다시 보정해 주세요.')
    return np.column_stack((-edges[:,1],edges[:,0]))/lengths[:,None]


class BoundaryModel:
    n_features = 6
    nonlinear = (0,1)

    def __init__(self,regions):
        self.regions = regions
        self.hull = convex_hull([p for r in regions for p in r['polygon']])

    def diagnose(self,features,monitors,sensitivity='normal'):
        if features is None:
            return {'monitor':None,'region_monitor':None,'zone':'missing','reason':'방향 측정 없음'}
        point = np.asarray(features,dtype=float)[:2]
        if len(point)!=2 or not np.isfinite(point).all():
            return {'monitor':None,'region_monitor':None,'zone':'missing','reason':'방향 값 비정상'}
        scale = BUFFER_SCALE.get(sensitivity,2.)
        available = {m.index for m in monitors}
        core,inside,near = [],[],[]
        diagnostics = []
        for r in self.regions:
            if r['monitor'] not in available:
                continue
            polygon = np.asarray(r['polygon'])
            normals = edge_geometry(polygon)
            distances = np.einsum('ij,ij->i',point-polygon,normals)
            margins = np.asarray(r['edge_noise'])*scale
            index = r['monitor']
            if np.all(distances>=margins): core.append(index)
            if np.all(distances>=0): inside.append(index)
            if np.all(distances>=-margins): near.append(index)
            diagnostics.append({'monitor':index,'nearest_edge':float(distances.min()),
                                'core_clearance':float((distances-margins).min())})
        result = {'monitor':None,'region_monitor':inside[0] if len(inside)==1 else None,
                  'zone':'boundary','angles':point.tolist(),'edges':diagnostics,
                  'reason':'화면 경계 버퍼: 기존 집중 유지'}
        if len(core)==1 and all(i==core[0] for i in near):
            result.update(monitor=core[0],region_monitor=core[0],zone='interior',
                          reason='화면 내부: 확실한 모니터 판정')
        elif not near:
            normals = edge_geometry(self.hull)
            between = np.all(np.einsum('ij,ij->i',point-self.hull,normals)>=0)
            result.update(zone='between' if between else 'outside',
                          reason='화면 사이 버퍼: 기존 집중 유지' if between else
                                 '방향 불확실: 기존 집중 유지')
        return result

    def to_dict(self):
        return {'kind':KIND,'schema':SCHEMA,'regions':self.regions}

    @classmethod
    def from_dict(cls,data):
        return cls(data['regions'])


def fit_boundaries(sessions,monitors):
    sessions = [s for s in sessions if s.get('boundary_schema')==SCHEMA]
    if not sessions:
        raise ValueError('9점 경계 보정이 필요합니다.')
    medians = {m.index:[] for m in monitors}
    residuals = {m.index:[] for m in monitors}
    centers = {m.index:[] for m in monitors}
    for session in sessions:
        if len(session['samples'])!=len(session['targets']):
            raise ValueError('경계 보정 표본과 표적 수가 일치하지 않습니다.')
        groups = {}
        for features,target in zip(session['samples'],session['targets']):
            monitor = monitor_at(monitors,*target)
            if monitor is None:
                raise ValueError('보정 표적의 모니터를 찾을 수 없습니다.')
            uv = monitor.rect.normalize(*target)
            key = (monitor.index,round(uv[0],3),round(uv[1],3))
            groups.setdefault(key,[]).append(np.asarray(features,dtype=float)[:2])
        for monitor in monitors:
            keys = [key for key in groups if key[0]==monitor.index]
            grid = {(round(k[1],2),round(k[2],2)) for k in keys}
            expected = {(u,v) for u in (.03,.5,.97) for v in (.03,.5,.97)}
            if grid!=expected:
                raise ValueError(f'{monitor.index+1}번 화면의 9점 경계 보정을 완료해 주세요.')
            for key in keys:
                values = np.asarray(groups[key])
                if len(values)<12 or not np.isfinite(values).all():
                    raise ValueError('경계 표적의 유효 표본이 부족합니다. 다시 보정해 주세요.')
                median = np.median(values,axis=0)
                medians[monitor.index].append(median)
                # Only within-target residuals estimate jitter, never the
                # direction differences between separate targets/sessions.
                residuals[monitor.index].extend(values-median)
                if key[1:]==(.5,.5): centers[monitor.index].append(median)
    regions = []
    for monitor in monitors:
        polygon = convex_hull(medians[monitor.index])
        normals = edge_geometry(polygon)
        noise = np.asarray(residuals[monitor.index])
        widths = np.maximum(.15,np.quantile(np.abs(noise@normals.T),.95,axis=0))
        center = np.median(centers[monitor.index],axis=0)
        distances = np.einsum('ij,ij->i',center-polygon,normals)
        if np.any(distances<=widths*BUFFER_SCALE['normal']):
            raise ValueError(f'{monitor.index+1}번 화면의 흔들림이 경계 범위보다 큽니다. 자세를 안정시키고 다시 보정해 주세요.')
        regions.append({'monitor':monitor.index,'polygon':polygon.tolist(),
                        'edge_noise':widths.tolist(),'center':center.tolist()})
    return BoundaryModel(regions)


class BoundaryFocus:
    """Ambiguity pauses acquisition/deepening; only confirmed interior switches release."""
    def __init__(self,seconds=3.,grace=.7,confirm_seconds=.2):
        self.seconds,self.grace,self.confirm_seconds = seconds,grace,confirm_seconds
        self.active = self.candidate = None
        self.since = 0.
        self.last_time = None
        self.last_candidate = None
        self.elapsed = 0.
        self.switch_candidate = None
        self.switch_elapsed = 0.
        self.switch_frames = 0
        self.uncertain_since = None

    def update(self,candidate,now,blink=False):
        if blink: candidate = None
        dt = max(0.,now-self.last_time) if self.last_time is not None else 0.
        if dt>self.grace:
            self.elapsed = 0.
        if dt>min(self.grace,.25):
            self.switch_candidate = None
        previous = self.last_candidate
        self.last_candidate,self.last_time = candidate,now
        if candidate is None:
            if self.uncertain_since is None: self.uncertain_since = now
            if self.active is None and now-self.uncertain_since>self.grace:
                self.candidate,self.elapsed = None,0.
            self.switch_candidate = None
            return self.active
        self.uncertain_since = None
        if self.active is not None:
            if candidate==self.active:
                self.switch_candidate = None
                return self.active
            if candidate!=self.switch_candidate or previous!=candidate:
                self.switch_candidate,self.switch_elapsed,self.switch_frames = candidate,0.,1
            else:
                self.switch_elapsed += dt
                self.switch_frames += 1
            if self.switch_elapsed+1e-9>=self.confirm_seconds and self.switch_frames>=3:
                self.active = None
                self.candidate,self.elapsed,self.since = candidate,0.,now
                self.switch_candidate = None
            return self.active
        if candidate!=self.candidate:
            self.candidate,self.elapsed = candidate,0.
        elif previous==candidate and dt<=self.grace:
            self.elapsed += dt
        self.since = now-self.elapsed
        if self.elapsed>=self.seconds:
            self.active = candidate
        return self.active
