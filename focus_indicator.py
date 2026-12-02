"""Click-through screen-edge tracking feedback, independent of focus decisions."""
import math
import numpy as np
from PySide6.QtCore import Qt,QPointF,QRectF
from PySide6.QtGui import QColor,QPainter,QRegion,QLinearGradient,QPixmap,QImage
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
            band = self.inset+self.thickness+100
            self.setMask(QRegion(self.rect())-QRegion(self.rect().adjusted(band,band,-band,-band)))
        else:
            self.clearMask()
            width = min(self.maximum_width,max(40,monitor.rect.w-32))
            height = self.inset+self.thickness+100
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
            if self.mode=='outline':
                self.paint_outline_wave(p,distance,width,alpha)
            else:
                self.paint_bands(p,width,alpha,distance,wave=True)

    def paint_outline_wave(self,p,distance,width,alpha):
        """A continuous Gaussian light front with rounded, seamless corners."""
        ratio = self.devicePixelRatioF()
        edge = round((self.edge_inset()+distance+width/2)*ratio)/ratio
        right,bottom = round((self.width()-edge)*ratio)/ratio,round((self.height()-edge)*ratio)/ratio
        w,h = max(0.,right-edge),max(0.,bottom-edge)
        level = self.feedback.level
        hx,vy = w*level/2,h*level/2
        radius = min(16+distance*.4,hx*.5,vy*.5)
        if radius<=0: return
        pad = math.ceil(width*1.3*ratio)/ratio
        size = math.ceil((radius+2*pad)*ratio)
        axis = (np.arange(size,dtype=np.float32)+.5)/ratio-pad
        xx,yy = np.meshgrid(axis,axis)
        qx,qy = radius-xx,radius-yy
        signed = np.hypot(np.maximum(qx,0),np.maximum(qy,0))+np.minimum(np.maximum(qx,qy),0)-radius
        intensity = np.exp(-.5*(signed/(width*.35))**2)
        for position,extent,total in ((xx,hx,w),(yy,vy,h)):
            fade = min(36.,extent*.75,(1-level)*total)
            if fade>0:
                factor = np.clip((extent-position)/fade,0,1)
                intensity *= factor*factor*(3-2*factor)
        color = self.display_color()
        rgba = np.empty((size,size,4),dtype=np.uint8)
        rgba[:,:,:3] = color.getRgb()[:3]
        rgba[:,:,3] = np.round(np.clip(intensity*alpha*255,0,255)).astype(np.uint8)
        image = QImage(rgba.data,size,size,rgba.strides[0],QImage.Format.Format_RGBA8888).copy()
        image.setDevicePixelRatio(ratio)
        for x,y,sx,sy in ((edge,edge,1,1),(right,edge,-1,1),
                          (edge,bottom,1,-1),(right,bottom,-1,-1)):
            p.save()
            p.translate(x,y)
            p.scale(sx,sy)
            p.drawImage(QPointF(-pad,-pad),image)
            for horizontal,extent in ((True,hx),(False,vy)):
                start = size/ratio-pad
                if extent<=start: continue
                rect = QRectF(start,-pad,extent-start,2*pad) if horizontal else QRectF(-pad,start,2*pad,extent-start)
                gradient = QLinearGradient(0,-pad,0,pad) if horizontal else QLinearGradient(-pad,0,pad,0)
                for step in range(49):
                    position = step/48
                    sample = QColor(color)
                    sample.setAlphaF(alpha*math.exp(-.5*((2*position-1)*pad/(width*.35))**2))
                    gradient.setColorAt(position,sample)
                a,b = ((start,0),(extent,0)) if horizontal else ((0,start),(0,extent))
                if level<.999:
                    self.paint_tapered_strip(p,rect,gradient,a,b)
                else:
                    p.fillRect(rect,gradient)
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
            stops = ((0,0.),(.15,.04),(.3,.35),(.5,1.),(.7,.35),(.85,.04),(1,0.)) if wave else ((0,1.),(.15,.85),(.5,.3),(1,0.))
            for position,alpha in stops:
                color = self.display_color()
                color.setAlphaF(opacity*alpha)
                gradient.setColorAt(position,color)
            if self.mode=='outline' and self.feedback.level<.999:
                self.paint_tapered_strip(p,rect,gradient,a,b)
            else:
                p.fillRect(rect,gradient)

    def paint_tapered_strip(self,p,rect,gradient,a,b):
        if rect.isEmpty(): return
        ratio = self.devicePixelRatioF()
        layer = QPixmap(math.ceil(rect.width()*ratio),math.ceil(rect.height()*ratio))
        layer.setDevicePixelRatio(ratio)
        layer.fill(Qt.GlobalColor.transparent)
        brush = QPainter(layer)
        gradient.setStart(gradient.start()-rect.topLeft())
        gradient.setFinalStop(gradient.finalStop()-rect.topLeft())
        brush.fillRect(QRectF(0,0,rect.width(),rect.height()),gradient)
        horizontal = a[1]==b[1]
        length = rect.width() if horizontal else rect.height()
        extent = self.width() if horizontal else self.height()
        taper = min(.75,36/length,(1-self.feedback.level)*extent/length)
        fade = QLinearGradient(0,0,rect.width() if horizontal else 0,0 if horizontal else rect.height())
        at_start = b[0]<a[0] if horizontal else b[1]<a[1]
        for pos,alpha in (((0,0),(taper,255),(1,255)) if at_start else ((0,255),(1-taper,255),(1,0))):
            fade.setColorAt(pos,QColor(0,0,0,alpha))
        brush.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        brush.fillRect(QRectF(0,0,rect.width(),rect.height()),fade)
        brush.end()
        p.drawPixmap(rect.topLeft(),layer)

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
        phase = (elapsed%2.2)/2.2
        risk = self.feedback.loss_progress
        distance = (1-(1-phase)**2)*(18+18*risk)
        width = 14+self.thickness+8*risk
        alpha = self.opacity*(.4+.35*risk)*math.sin(math.pi*phase)**2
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
