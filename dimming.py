"""Time-based focus depth and asymmetric opacity transitions."""
import math


def exponential_depth(progress):
    """Normalized exponential: exactly 0 at start, 1 at completion."""
    progress = min(1.,max(0.,progress))
    return math.expm1(4.*progress)/math.expm1(4.)


class FaceAbsence:
    def __init__(self):
        self.missing_since = None

    def update(self, face_present, now, delay):
        # None means no trustworthy observation (e.g. covered lens / stopped camera).
        if face_present is None or bool(face_present):
            self.missing_since = None
            return False
        if self.missing_since is None:
            self.missing_since = now
        return now-self.missing_since >= delay


class FocusDepth:
    def __init__(self):
        self.active = None
        self.elapsed = 0.
        self.last_time = None
        self.was_valid = False

    def update(self, active, now, ramp_seconds, valid=True):
        if active != self.active or active is None:
            self.elapsed = 0.
        elif valid and self.was_valid and self.last_time is not None:
            self.elapsed += max(0.,now-self.last_time)
        self.active,self.last_time,self.was_valid = active,now,valid
        if active is None:
            return 0.
        return exponential_depth(self.elapsed/max(.1,ramp_seconds))


class OpacityFader:
    def __init__(self):
        self.current = self.target = 0.
        self.dim_start = None
        self.dim_elapsed = 0.

    def set_target(self, target, immediate=False):
        target = min(.9,max(0.,target))
        if target <= self.current or self.target <= self.current:
            self.dim_start = None
            self.dim_elapsed = 0.
        self.target = target
        if immediate:
            self.current = self.target
            self.dim_start = None
            self.dim_elapsed = 0.

    def step(self, dt, maximum, dim_seconds):
        speed = max(.01,maximum)/max(.1,dim_seconds)
        if self.target < self.current:
            self.dim_start = None
            self.dim_elapsed = 0.
            self.current = max(self.target,self.current-2*speed*max(0.,dt))
        elif self.target > self.current:
            if self.dim_start is None:
                self.dim_start = self.current
                self.dim_elapsed = 0.
            self.dim_elapsed += max(0.,dt)
            distance = self.target-self.dim_start
            duration = distance/speed
            value = self.dim_start+distance*exponential_depth(self.dim_elapsed/max(1e-9,duration))
            self.current = min(self.target,max(self.current,value))
        return self.current
