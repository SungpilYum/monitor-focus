"""Time-based focus depth and asymmetric opacity transitions."""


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
        return .25+.75*min(1.,self.elapsed/max(.1,ramp_seconds))


class OpacityFader:
    def __init__(self):
        self.current = self.target = 0.

    def set_target(self, target, immediate=False):
        self.target = min(.9,max(0.,target))
        if immediate:
            self.current = self.target

    def step(self, dt, maximum, dim_seconds):
        speed = max(.01,maximum)/max(.1,dim_seconds)
        if self.target < self.current:
            self.current = max(self.target,self.current-2*speed*max(0.,dt))
        else:
            self.current = min(self.target,self.current+speed*max(0.,dt))
        return self.current
