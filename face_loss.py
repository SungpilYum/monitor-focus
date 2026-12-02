"""A bounded grace period only for face loss after focus is already locked."""


class LockedFaceLoss:
    def __init__(self):
        self.started = None
        self.monitor = None
        self.holding = False
        self.expired = False

    def update(self,face_present,now,locked_monitor,seconds):
        self.expired = False
        if face_present or locked_monitor is None or seconds<=0:
            self.started,self.monitor,self.holding = None,None,False
            return False
        if self.started is None or self.monitor!=locked_monitor:
            self.started,self.monitor = now,locked_monitor
        self.holding = now-self.started<seconds
        self.expired = not self.holding
        return self.holding
