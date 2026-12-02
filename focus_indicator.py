"""Click-through top-edge tracking feedback, independent of focus decisions."""
import math
from PySide6.QtCore import Qt,QPointF
from PySide6.QtGui import QColor,QPainter,QPen
from PySide6.QtWidgets import QWidget


class TrackingFeedback:
    def __init__(self):
        self.level = 0.
        self.anchor = 0.
        self.missing_since = None
        self.shaking = False
        self.last_time = None
        self.recovering = False

    def update(self,valid,now,level,grace=.4):
        dt = max(0.,now-self.last_time) if self.last_time is not None else 0.
        self.last_time = now
        if valid:
            target = max(.08,min(1.,level))
            self.recovering = self.recovering or self.missing_since is not None
            if self.recovering:
                step = min(.1,dt)*1.5
                self.level += max(-step,min(step,target-self.level))
                self.recovering = abs(self.level-target)>1e-6
            else:
                self.level = target
            self.anchor = self.level
            self.missing_since = None
            self.shaking = False
        else:
            self.recovering = False
            if self.missing_since is None:
                self.missing_since = now
                self.anchor = self.level
            elapsed = max(0.,now-self.missing_since-grace)
            self.shaking = now-self.missing_since>=grace
            self.level = self.anchor*max(0.,1.-elapsed/3.)
        return self.level


class FocusIndicator(QWidget):
    def __init__(self):
        super().__init__(None,Qt.WindowType.Tool|Qt.WindowType.FramelessWindowHint|
                         Qt.WindowType.WindowStaysOnTopHint|Qt.WindowType.WindowTransparentForInput|
                         Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.feedback = TrackingFeedback()
        self.color = '#8ce5c5'
        self.thickness = 3
        self.opacity = .6
        self.shake_enabled = True
        self.now = 0.
        self.maximum_width = 300
        self.monitor = None

    def configure(self,color,width,thickness,opacity,shake):
        self.color,self.maximum_width,self.thickness,self.opacity,self.shake_enabled = color,width,thickness,opacity,shake

    def display(self,monitor,valid,now,level):
        if self.monitor!=monitor.index:
            self.feedback = TrackingFeedback()
        self.monitor = monitor.index
        width = min(self.maximum_width,max(40,monitor.rect.w-32))
        self.setGeometry(int(monitor.rect.x+(monitor.rect.w-width)/2)-8,
                         monitor.rect.y+6,width+16,36)
        self.feedback.update(valid,now,level)
        self.now = now
        if self.feedback.level>.001:
            self.show()
            self.update()
        else:
            self.hide()

    def clear(self):
        self.feedback = TrackingFeedback()
        self.monitor = None
        self.hide()

    def paintEvent(self,event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        length = (self.width()-16)*self.feedback.level
        offset = math.sin(self.now*math.tau*5)*2 if self.feedback.shaking and self.shake_enabled else 0.
        left = (self.width()-length)/2+offset
        for width,alpha in ((self.thickness+8,.08),(self.thickness+4,.14),(self.thickness,1.)):
            color = QColor(self.color)
            color.setAlphaF(self.opacity*alpha)
            p.setPen(QPen(color,width,Qt.PenStyle.SolidLine,Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(left,18),QPointF(left+length,18))
