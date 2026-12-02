"""Compact dashboard and tray artwork, independent of tracking logic."""
from PySide6.QtCore import QRectF, Qt, QEvent
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QWheelEvent
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
                              QSpinBox, QDoubleSpinBox, QStyleOptionSpinBox, QStyle,
                              QScrollArea,QComboBox)
from i18n import Label as QLabel, Button as QPushButton, tr


class _ClickOnlySpin:
    """Explicit typing or one arrow click per step; no drag/wheel/hold changes."""
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.setAccelerated(False)
        self.setAcceptDrops(False)
        self.lineEdit().setAcceptDrops(False)
        self.lineEdit().setDragEnabled(False)
        self.lineEdit().installEventFilter(self)

    def wheelEvent(self,event):
        event.ignore()  # Let the settings page scroll without changing this value.

    def mouseMoveEvent(self,event):
        event.accept()

    def eventFilter(self,watched,event):
        if watched is self.lineEdit() and event.type()==QEvent.Type.MouseMove and event.buttons():
            event.accept()
            return True
        return super().eventFilter(watched,event)

    def mousePressEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:
            option = QStyleOptionSpinBox()
            self.initStyleOption(option)
            hit = self.style().hitTestComplexControl(QStyle.ComplexControl.CC_SpinBox,
                option,event.position().toPoint(),self)
            if hit in (QStyle.SubControl.SC_SpinBoxUp,QStyle.SubControl.SC_SpinBoxDown):
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                self.interpretText()
                self.stepBy(1 if hit==QStyle.SubControl.SC_SpinBoxUp else -1)
                event.accept()
                return  # Do not start Qt's held-button autorepeat timer.
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self,event):
        self.mousePressEvent(event)


class ClickOnlySpinBox(_ClickOnlySpin,QSpinBox): pass
class ClickOnlyDoubleSpinBox(_ClickOnlySpin,QDoubleSpinBox): pass


class SettingsScrollArea(QScrollArea):
    """Wheel gestures always scroll the page, including over focused controls/popups."""
    def setWidget(self,widget):
        super().setWidget(widget)
        targets = [widget,*widget.findChildren(QWidget)]
        for combo in widget.findChildren(QComboBox):
            targets.extend([combo.view(),combo.view().viewport(),*combo.view().findChildren(QWidget)])
        for target in targets:
            target.installEventFilter(self)

    def eventFilter(self,watched,event):
        if event.type()==QEvent.Type.Wheel and watched is not self.viewport():
            for combo in self.widget().findChildren(QComboBox):
                if combo.view().isVisible(): combo.hidePopup()
            position = self.viewport().mapFromGlobal(event.globalPosition().toPoint())
            forwarded = QWheelEvent(position,event.globalPosition(),event.pixelDelta(),event.angleDelta(),
                event.buttons(),event.modifiers(),event.phase(),event.inverted())
            # Call the scrollbar handler directly: viewport dispatch can route the
            # event back to the hovered control and recurse on Windows.
            if not event.pixelDelta().isNull():
                bar = self.verticalScrollBar()
                bar.setValue(bar.value()-event.pixelDelta().y())
            else:
                self.verticalScrollBar().wheelEvent(forwarded)
            event.accept()
            return True
        return super().eventFilter(watched,event)

STYLE = '''
QMainWindow, QDialog, QWidget#dashboard { background: #10171b; color: #eaf2f2; }
QWidget { font-family: 'Segoe UI'; font-size: 13px; }
QLabel { color: #c4d0d4; background: transparent; }
QLabel#brand { color: #f2faf8; font-size: 20px; font-weight: 600; }
QLabel#eyebrow { color: #7caaa1; font-size: 11px; font-weight: 600; }
QLabel#headline { color: #f1f8f6; font-size: 29px; font-weight: 600; }
QLabel#caption { color: #84979d; font-size: 12px; }
QLabel#pill { color: #b5c6c8; background: #243136; border-radius: 11px; padding: 5px 12px; }
QFrame#card { background: #172126; border: 1px solid #29383d; border-radius: 18px; }
QPushButton { color: #dbe7e8; background: #1d2b30; border: 1px solid #33454b;
 border-radius: 11px; padding: 11px 17px; font-weight: 600; }
QPushButton:hover { background: #283b40; border-color: #52706f; }
QPushButton:pressed { background: #34494c; }
QPushButton:disabled { color: #63797d; background: #1b252a; border-color: #28363b; }
QPushButton#primary { color: #0c2822; background: #8ce5c5; border: none; font-size: 15px; padding: 15px; }
QPushButton#primary:hover { background: #b0f2da; }
QPushButton#primary[running='true'] { color: #f6d4c5; background: #503d36; }
QPushButton#primary[running='true']:hover { background: #674a40; }
QPushButton#gear { font-size: 20px; padding: 4px; border-radius: 10px; }
QScrollArea, QScrollArea > QWidget > QWidget { background: #10171b; border: none; }
QComboBox, QSpinBox, QDoubleSpinBox { background: #1c2b31; color: #e1eeeb; border: 1px solid #3a5157;
 border-radius: 6px; padding: 8px; min-height: 19px; }
QComboBox QAbstractItemView { background: #1c2b31; color: #e1eeeb; selection-background-color: #34564c; }
QCheckBox { color: #d1e0e0; spacing: 9px; padding: 4px; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #67827e; border-radius: 4px; }
QCheckBox::indicator:checked { background: #8ce5c5; }
QMenu { background: #172126; color: #e1eeeb; border: 1px solid #33454b; padding: 6px; }
QMenu::item { padding: 8px 24px; border-radius: 5px; }
QMenu::item:selected { background: #34564c; }
QToolTip { background: #24383d; color: white; border: 1px solid #52706f; padding: 6px; }
QScrollBar:vertical { background: #142025; width: 8px; margin: 0; border: none; }
QScrollBar::handle:vertical { background: #40595b; min-height: 32px; border-radius: 4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
'''


def app_icon(active=False):
    pixmap = QPixmap(64,64)
    pixmap.fill(Qt.GlobalColor.transparent)
    p = QPainter(pixmap)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor('#142b29'))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(2,2,60,60,16,16)
    color = QColor('#8ce5c5' if active else '#95b2ad')
    p.setPen(QPen(color,3))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawRoundedRect(12,15,40,29,6,6)
    p.drawLine(25,51,39,51)
    p.drawLine(32,44,32,51)
    p.setBrush(color)
    p.drawEllipse(27,24,10,10)
    p.end()
    return QIcon(pixmap)


class MonitorMap(QWidget):
    def __init__(self,monitors):
        super().__init__()
        self.monitors = monitors
        self.active = None
        self.progress = 0.
        self.locked = False
        self.dimming_started = False
        self.frame_progress = 0.
        self.flash = 0.
        self.darkness = {}
        self.targets = {}
        self.setMinimumHeight(190)

    def set_preview(self,monitor=None,progress=0.,locked=False):
        if monitor!=self.active:
            self.frame_progress = 0.
            self.flash = 0.
        if monitor!=self.active or not locked:
            self.dimming_started = False
        self.active = monitor
        self.progress = max(0.,min(1.,progress))
        self.locked = locked and monitor is not None
        self.targets = {m.index:(self.progress if monitor is not None and m.index!=monitor else 0.)
                        for m in self.monitors}
        self.update()

    def set_dimming_started(self,started):
        if started and not self.dimming_started:
            self.flash = 1.
        self.dimming_started = started

    def animate(self,dt):
        self.frame_progress += max(-dt*2.,min(dt*2.,self.progress-self.frame_progress))
        self.flash = max(0.,self.flash-dt*1.8)
        for index,target in self.targets.items():
            current = self.darkness.get(index,0.)
            step = max(0.,dt)*4.
            self.darkness[index] = min(target,current+step) if target>current else max(target,current-step)
        if self.isVisible(): self.update()

    def paintEvent(self,event):
        if not self.monitors:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        left = min(m.rect.x for m in self.monitors)
        top = min(m.rect.y for m in self.monitors)
        right = max(m.rect.right for m in self.monitors)
        bottom = max(m.rect.bottom for m in self.monitors)
        scale = min((self.width()-24)/(right-left),(self.height()-30)/(bottom-top))
        x0 = (self.width()-(right-left)*scale)/2
        y0 = (self.height()-(bottom-top)*scale)/2-6
        for m in self.monitors:
            r = m.rect
            rect = QRectF(x0+(r.x-left)*scale+4,y0+(r.y-top)*scale+4,
                          r.w*scale-8,r.h*scale-8)
            active = m.index == self.active
            locked = active and self.locked
            closed = locked and self.dimming_started
            amount = self.darkness.get(m.index,0.)
            bright,dark = QColor('#b5c6c8'),QColor('#1d2c32')
            fill = QColor(*[round(a+(b-a)*amount) for a,b in zip(bright.getRgb()[:3],dark.getRgb()[:3])])
            p.setBrush(fill)
            p.setPen(QPen(QColor('#8ce5c5' if closed else '#486067'),2 if closed else 1.4))
            p.drawRoundedRect(rect,7,7)
            p.setPen(QColor('#10171b' if amount<.55 else '#84979d'))
            p.drawText(rect,Qt.AlignmentFlag.AlignCenter,str(m.index+1))
            p.setPen(QPen(QColor('#8ce5c5' if locked else '#486067'),2))
            p.drawLine(int(rect.center().x()),int(rect.bottom()+2),int(rect.center().x()),int(rect.bottom()+9))
            p.drawLine(int(rect.center().x()-10),int(rect.bottom()+9),int(rect.center().x()+10),int(rect.bottom()+9))
            if closed:
                p.setBrush(Qt.BrushStyle.NoBrush)
                for width,alpha in ((10,.08+self.flash*.08),(6,.15+self.flash*.12),(2.5,.85)):
                    color = QColor('#8ce5c5')
                    color.setAlphaF(alpha)
                    p.setPen(QPen(color,width))
                    p.drawRoundedRect(rect,7,7)
            elif active:
                p.setPen(QPen(QColor('#8ce5c5'),2.5))
                gap = 2.+12.*(1.-self.frame_progress)
                for x,y,dx,dy in ((rect.left()-gap,rect.top()-gap,1,1),
                                  (rect.right()+gap,rect.top()-gap,-1,1),
                                  (rect.left()-gap,rect.bottom()+gap,1,-1),
                                  (rect.right()+gap,rect.bottom()+gap,-1,-1)):
                    p.drawLine(int(x),int(y),int(x+dx*11),int(y))
                    p.drawLine(int(x),int(y),int(x),int(y+dy*11))


class Dashboard(QWidget):
    def __init__(self,monitors):
        super().__init__()
        self.setObjectName('dashboard')
        box = QVBoxLayout(self)
        box.setContentsMargins(30,26,30,24)
        box.setSpacing(16)
        header = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(app_icon(True).pixmap(36,36))
        header.addWidget(logo)
        brand = QLabel('MONITOR FOCUS')
        brand.setObjectName('brand')
        header.addWidget(brand)
        header.addStretch()
        self.settings = QPushButton('⚙')
        self.settings.setObjectName('gear')
        self.settings.setFixedSize(38,38)
        self.settings.setToolTip(tr('설정'))
        self.settings.setAccessibleName(tr('설정 열기'))
        header.addWidget(self.settings)
        box.addLayout(header)
        box.addSpacing(12)
        card = QFrame()
        card.setObjectName('card')
        inside = QVBoxLayout(card)
        inside.setContentsMargins(18,16,18,16)
        row = QHBoxLayout()
        row.addStretch()
        self.pill = QLabel('READY')
        self.pill.setObjectName('pill')
        row.addWidget(self.pill)
        row.addStretch()
        self.summary = QLabel(f'화면 {len(monitors)}개',self)
        self.summary.setObjectName('caption')
        self.summary.hide()
        inside.addLayout(row)
        self.map = MonitorMap(monitors)
        inside.addWidget(self.map)
        self.message = QLabel('',self)
        self.message.setWordWrap(True)
        inside.addWidget(self.message)
        self.message.hide()  # Detailed messages remain available in Settings.
        box.addWidget(card)
        self.start = QPushButton('LOCK IN')
        self.start.setObjectName('primary')
        box.addWidget(self.start)
        actions = QHBoxLayout()
        self.calibrate = QPushButton('재보정')
        self.validate = QPushButton('정확도 검증')
        actions.addWidget(self.calibrate)
        actions.addWidget(self.validate)
        box.addLayout(actions)
        box.addStretch()
        self.footer = QLabel('',self)
        self.footer.setObjectName('caption')
        self.footer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.footer.hide()
