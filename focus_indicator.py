"""Click-through screen-edge tracking feedback, independent of focus decisions."""
import math
from PySide6.QtCore import Qt,QPointF,QRectF
from PySide6.QtGui import QColor,QPainter,QRegion,QLinearGradient
from PySide6.QtWidgets import QWidget


class TrackingFeedback:
    def __init__(self):
        self.level = 0.
        self.anchor = 0.
        self.missing_since = None
        self.shaking = False
        self.last_time = None
        self.recovering = False
        self.loss_progress = 0.

    def update(self,valid,now,level,grace=.4,loss_seconds=None):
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
            self.loss_progress = 0.
        else:
            self.recovering = False
            if self.missing_since is None:
                self.missing_since = now
                self.anchor = self.level
            elapsed = max(0.,now-self.missing_since-grace)
            self.shaking = now-self.missing_since>=grace
            duration = 3. if loss_seconds is None else max(.1,loss_seconds-grace)
            self.loss_progress = min(1.,elapsed/duration)
            self.level = self.anchor*(1.-self.loss_progress)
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
        self.warning = False
        self.mode = 'top'
        self.warning_color = '#ff4545'
        self.inset = 0

    def configure(self,color,width,thickness,opacity,shake,mode='top',warning_color='#ff4545',inset=0):
        self.color,self.maximum_width,self.thickness,self.opacity,self.shake_enabled = color,width,thickness,opacity,shake
        self.mode = mode if mode in ('outline','top','bottom') else 'outline'
        self.warning_color = warning_color
        self.inset = max(0,min(100,int(inset)))

    def display(self,monitor,valid,now,level,loss_seconds=None,warning=False):
        if self.monitor!=monitor.index:
            self.feedback = TrackingFeedback()
        self.monitor = monitor.index
        if self.mode=='outline':
            self.setGeometry(monitor.rect.x,monitor.rect.y,monitor.rect.w,monitor.rect.h)
            # Keep the center out of the native window's visible region.
            band = self.inset+self.thickness+24
            self.setMask(QRegion(self.rect())-QRegion(self.rect().adjusted(band,band,-band,-band)))
        else:
            self.clearMask()
            width = min(self.maximum_width,max(40,monitor.rect.w-32))
            height = self.inset+self.thickness+24
            y = monitor.rect.y if self.mode=='top' else monitor.rect.y+monitor.rect.h-height
            self.setGeometry(int(monitor.rect.x+(monitor.rect.w-width)/2)-8,y,width+16,height)
        self.warning = warning
        self.feedback.update(valid,now,level,loss_seconds=loss_seconds)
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
        dx,dy = self.shake_offset()
        p.translate(dx,dy)
        level = self.feedback.level
        depth = (self.thickness+8)*(.5+.5*level)
        opacity = self.opacity*(.3+.7*max(level,self.feedback.loss_progress))
        edge = self.edge_inset()
        for a,b in self.segments():
            if a[1]==b[1]:
                inward = 1 if self.mode=='top' or (self.mode=='outline' and a[1]==edge) else -1
                start,end = QPointF(0,a[1]),QPointF(0,a[1]+inward*depth)
                rect = QRectF(min(a[0],b[0]),min(start.y(),end.y()),abs(a[0]-b[0]),depth)
            else:
                inward = 1 if a[0]==edge else -1
                start,end = QPointF(a[0],0),QPointF(a[0]+inward*depth,0)
                rect = QRectF(min(start.x(),end.x()),min(a[1],b[1]),depth,abs(a[1]-b[1]))
            gradient = QLinearGradient(start,end)
            for position,alpha in ((0,1.),(.15,.85),(.5,.3),(1,0.)):
                color = self.display_color()
                color.setAlphaF(opacity*alpha)
                gradient.setColorAt(position,color)
            p.fillRect(rect,gradient)

    def edge_inset(self):
        # Briefly move inward while shaking so an edge-flush frame stays visible.
        guard = (6 if self.warning else 2) if self.mode=='outline' and self.feedback.shaking and self.shake_enabled else 0
        return min(self.inset+guard,max(0.,min(self.width(),self.height())/2-1))

    def display_color(self):
        # Reach the warning color before the hold expires, while still visible.
        amount = min(1.,self.feedback.loss_progress/.9)
        start,end = QColor(self.color),QColor(self.warning_color)
        return QColor.fromRgbF(*(a+(b-a)*amount for a,b in zip(start.getRgbF()[:3],end.getRgbF()[:3])))

    def shake_offset(self):
        if not self.feedback.shaking or not self.shake_enabled:
            return 0.,0.
        amplitude = 6 if self.warning else 2
        return (math.sin(self.now*math.tau*5)*amplitude,
                math.sin(self.now*math.tau*7)*amplitude*.6 if self.mode=='outline' else 0.)

    def segments(self):
        level = max(0.,min(1.,self.feedback.level))
        if self.mode!='outline':
            length = (self.width()-16)*level
            left = (self.width()-length)/2
            y = self.inset if self.mode=='top' else self.height()-self.inset
            return [((left,y),(left+length,y))]
        inset = self.edge_inset()
        left,top,right,bottom = inset,inset,self.width()-inset,self.height()-inset
        horizontal,vertical = (right-left)*level/2,(bottom-top)*level/2
        # Each corner grows along both incident edges, meeting at edge centers.
        return [((x,y),(x+sx*horizontal,y)) for x,sx in ((left,1),(right,-1)) for y in (top,bottom)]+[
            ((x,y),(x,y+sy*vertical)) for y,sy in ((top,1),(bottom,-1)) for x in (left,right)]
