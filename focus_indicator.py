"""Click-through screen-edge tracking feedback, independent of focus decisions."""
import math
from PySide6.QtCore import Qt,QPointF,QRectF
from PySide6.QtGui import QColor,QPainter,QRegion,QLinearGradient,QPixmap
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
        self.wave_enabled = True
        self.now = 0.
        self.maximum_width = 300
        self.monitor = None
        self.warning = False
        self.mode = 'top'
        self.warning_color = '#ff4545'
        self.inset = 0

    def configure(self,color,width,thickness,opacity,shake,mode='top',warning_color='#ff4545',inset=0):
        self.color,self.maximum_width,self.thickness,self.opacity,self.wave_enabled = color,width,thickness,opacity,shake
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
            band = self.inset+self.thickness+64
            self.setMask(QRegion(self.rect())-QRegion(self.rect().adjusted(band,band,-band,-band)))
        else:
            self.clearMask()
            width = min(self.maximum_width,max(40,monitor.rect.w-32))
            height = self.inset+self.thickness+64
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
        if self.mode!='outline':
            # Multiply the inward fade by an independent fade at both bar ends.
            layer = QPixmap(self.size()*self.devicePixelRatioF())
            layer.setDevicePixelRatio(self.devicePixelRatioF())
            layer.fill(Qt.GlobalColor.transparent)
            brush = QPainter(layer)
            brush.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.paint_feedback(brush)
            a,b = self.segments()[0]
            length = b[0]-a[0]
            if length>0:
                fade = QLinearGradient(a[0],0,b[0],0)
                taper = min(.3,max(.08,24/length))
                for position,alpha in ((0,0),(taper,255),(1-taper,255),(1,0)):
                    fade.setColorAt(position,QColor(0,0,0,alpha))
                brush.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
                brush.fillRect(self.rect(),fade)
            brush.end()
            p.drawPixmap(0,0,layer)
        else:
            self.paint_feedback(p)

    def paint_feedback(self,p):
        level = self.feedback.level
        depth = (self.thickness+8)*(.5+.5*level)
        opacity = self.opacity*(.3+.7*max(level,self.feedback.loss_progress))
        self.paint_bands(p,depth,opacity)
        wave = self.wave_profile()
        if wave is not None:
            distance,width,alpha = wave
            p.save()
            if self.mode=='outline':
                inset = self.edge_inset()+distance
                p.setClipRect(QRectF(inset,inset,max(0.,self.width()-2*inset),max(0.,self.height()-2*inset)),Qt.ClipOperation.IntersectClip)
            self.paint_bands(p,width,alpha,distance,wave=True)
            p.restore()

    def paint_bands(self,p,depth,opacity,distance=0.,wave=False):
        edge = self.edge_inset()
        for a,b in self.segments():
            if a[1]==b[1]:
                inward = 1 if self.mode=='top' or (self.mode=='outline' and a[1]==edge) else -1
                start,end = QPointF(0,a[1]+inward*distance),QPointF(0,a[1]+inward*(distance+depth))
                rect = QRectF(min(a[0],b[0]),min(start.y(),end.y()),abs(a[0]-b[0]),depth)
            else:
                inward = 1 if a[0]==edge else -1
                start,end = QPointF(a[0]+inward*distance,0),QPointF(a[0]+inward*(distance+depth),0)
                rect = QRectF(min(start.x(),end.x()),min(a[1],b[1]),depth,abs(a[1]-b[1]))
            gradient = QLinearGradient(start,end)
            stops = ((0,0.),(.5,1.),(1,0.)) if wave else ((0,1.),(.15,.85),(.5,.3),(1,0.))
            for position,alpha in stops:
                color = self.display_color()
                color.setAlphaF(opacity*alpha)
                gradient.setColorAt(position,color)
            p.fillRect(rect,gradient)

    def edge_inset(self):
        return min(self.inset,max(0.,min(self.width(),self.height())/2-1))

    def display_color(self):
        # Reach the warning color before the hold expires, while still visible.
        amount = min(1.,self.feedback.loss_progress/.9)
        start,end = QColor(self.color),QColor(self.warning_color)
        return QColor.fromRgbF(*(a+(b-a)*amount for a,b in zip(start.getRgbF()[:3],end.getRgbF()[:3])))

    def wave_profile(self):
        if not self.feedback.shaking or not self.wave_enabled or self.feedback.missing_since is None:
            return None
        elapsed = max(0.,self.now-self.feedback.missing_since-.4)
        phase = (elapsed%1.4)/1.4
        risk = self.feedback.loss_progress
        distance = phase*(22+18*risk)
        width = 8+self.thickness*.5+6*risk
        alpha = self.opacity*(.45+.45*risk)*math.sin(math.pi*phase)
        return distance,width,alpha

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
