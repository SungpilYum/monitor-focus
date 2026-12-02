"""Profile-based cumulative calibration and sustained-focus dimming."""
import json
import random
import sys

# Some uv-managed Windows pythonw redirectors launch a console-subsystem
# python.exe. Detach this process only; never hide/close a shared terminal.
def detach_console():
    if sys.platform == 'win32':
        import ctypes
        ctypes.windll.kernel32.FreeConsole()


if __name__ == '__main__':
    detach_console()

import time
import threading
import hashlib
import os
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QThread, Signal, Qt, QTimer, QLockFile, QLocale
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                              QPushButton, QLabel, QSpinBox, QDoubleSpinBox, QCheckBox, QMessageBox,
                              QComboBox, QInputDialog, QHBoxLayout, QScrollArea,
                              QDialog, QSystemTrayIcon, QMenu, QColorDialog)
from eye_tracker.gaze.model import GazeModel
from eye_tracker.types import Monitor, Rect, layout_signature
from eye_tracker.vision.backends import create_backend
from profiles import (ProfileStore, fit_sessions, evaluate, should_promote, predict_monitor,
                      model_from_dict, diagnose_monitor)
from profiles import upgrade_direction_mapping
from profiles import should_adopt_boundary
from boundaries import BoundaryModel, BoundaryFocus, SCHEMA
from reconstruction import ReconstructionBackend, VERSION
from fusion import FusionBackend, VERSION as FUSION_VERSION
from live_monitor import LiveMonitor, preview_image
from dimming import FocusDepth, OpacityFader, FaceAbsence
from app_ui import Dashboard, STYLE, app_icon, SettingsScrollArea
from app_ui import ClickOnlySpinBox as QSpinBox, ClickOnlyDoubleSpinBox as QDoubleSpinBox
from focus_indicator import FocusIndicator
from face_loss import LockedFaceLoss
from i18n import (Label as QLabel, Button as QPushButton, CheckBox as QCheckBox,
                  ComboBox as QComboBox, Dialog as QDialog, tr, set_language, retranslate)
from platformdirs import user_data_path

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('MONITOR_FOCUS_DATA_DIR',
    str(ROOT / 'data' if (ROOT / 'pyproject.toml').is_file() and (ROOT / 'data').exists()
        else user_data_path('MonitorFocus',appauthor=False))))


def configure_capture(cap, reconstruction):
    width, height = (1280, 720) if reconstruction else (640, 480)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)


class Dwell:
    def __init__(self, seconds=0.3, grace=0.7):
        self.seconds = seconds
        self.candidate = self.active = None
        self.since = 0.0
        self.blink_since = None
        self.blink_grace = grace

    def update(self, candidate, now, blink=False):
        if blink or candidate is None:
            if self.blink_since is None:
                self.blink_since = now
            if now - self.blink_since >= self.blink_grace:
                self.candidate = self.active = None
            return self.active
        if self.blink_since is not None:
            paused = now - self.blink_since
            if paused >= self.blink_grace:
                self.candidate = self.active = None
            else:
                self.since += paused  # Closed-eye time never advances focus acquisition.
            self.blink_since = None
        if candidate is None:
            self.candidate = None
            self.active = None
            return None
        if candidate != self.candidate:
            self.candidate, self.since = candidate, now
            self.active = None
        if now - self.since >= self.seconds:
            self.active = candidate
        return self.active


class Dimmer(QWidget):
    def __init__(self, rect):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint |
                         Qt.WindowType.WindowTransparentForInput |
                         Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setGeometry(rect.x, rect.y, rect.w, rect.h)
        self.setStyleSheet('background-color: black;')
        self.fader = OpacityFader()

    def set_darkness(self, value, immediate=False):
        self.fader.set_target(value,immediate)
        if self.fader.current == 0 and self.fader.target == 0:
            self.hide()
        else:
            self.setWindowOpacity(self.fader.current)
            if not self.isVisible():
                self.show()

    def animate(self, dt, maximum, dim_seconds):
        opacity = self.fader.step(dt,maximum,dim_seconds)
        if opacity == 0 and self.fader.target == 0:
            self.hide()
        elif self.isVisible():
            self.setWindowOpacity(opacity)


def rotate_camera_frame(frame,degrees):
    rotations = {90:cv2.ROTATE_90_CLOCKWISE,180:cv2.ROTATE_180,270:cv2.ROTATE_90_COUNTERCLOCKWISE}
    if degrees not in (0,90,180,270):
        raise ValueError('Camera rotation must be 0, 90, 180 or 270 degrees')
    return frame if degrees==0 else cv2.rotate(frame,rotations[degrees])


class Camera(QThread):
    result = Signal(object)
    diagnostic = Signal(str)
    error = Signal(str)
    monitor = Signal(object)

    def __init__(self, index, reconstruction=False, fusion=False, rotation=0):
        super().__init__()
        self.index = index
        self.reconstruction = reconstruction
        self.fusion = fusion
        self.rotation = rotation
        self.monitor_enabled = threading.Event()

    def run(self):
        cap = backend = None
        try:
            cv2.setNumThreads(2)
            backend = (FusionBackend() if self.fusion else
                       ReconstructionBackend() if self.reconstruction else create_backend('facemesh'))
            cap = cv2.VideoCapture(self.index, cv2.CAP_DSHOW)
            if not cap.isOpened():
                raise RuntimeError('카메라를 열 수 없습니다. 장치 번호·권한·다른 앱 사용 여부를 확인하세요.')
            configure_capture(cap, self.reconstruction or self.fusion)
            while not self.isInterruptionRequested():
                start = time.monotonic()
                ok, frame = cap.read()
                if not ok:
                    raise RuntimeError('카메라 연결이 끊겼습니다. 중지 후 다시 시작하세요.')
                frame = rotate_camera_frame(frame,self.rotation)
                observation = backend.process(frame, time.monotonic())
                self.diagnostic.emit(getattr(backend, 'last_reason',
                    '인식 정상' if observation.usable else '눈·얼굴 특징 품질 부족'))
                self.result.emit(observation)
                if self.monitor_enabled.is_set():
                    packet = getattr(backend, 'monitor_packet', None)
                    self.monitor.emit({'pose':packet,'image':preview_image(frame,packet)})
                self.msleep(max(1, int((1 / 15 - (time.monotonic() - start)) * 1000)))
        except Exception as exc:
            self.error.emit(str(exc))
        finally:
            if cap is not None:
                cap.release()
            if backend is not None:
                backend.close()


class Target(QWidget):
    cancelled = Signal()
    retry_requested = Signal()

    def __init__(self):
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint)
        self.point = (0.5, 0.5)
        self.message = ''
        self.detail = ''

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#18202b'))
        p.setPen(QColor('white'))
        info_y = self.height()-95 if self.point[1]<.25 else 45
        p.drawText(30, info_y, tr(self.message))
        p.drawText(30, info_y+30, tr('점을 자연스럽게 바라보세요. Esc: 취소'))
        p.drawText(30, info_y+60, tr(self.detail))
        p.setBrush(QColor('#5ee9b5'))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(int(self.width()*self.point[0])-14,
                      int(self.height()*self.point[1])-14, 28, 28)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
        elif event.key() == Qt.Key.Key_Space:
            self.retry_requested.emit()


class Window(QMainWindow):
    def __init__(self, enable_tray=False):
        super().__init__()
        try:
            startup_settings = json.loads((DATA / 'settings.json').read_text(encoding='utf-8'))
        except (OSError,ValueError):
            startup_settings = {}
        default_language = ('ko' if (DATA / 'settings.json').exists() or
                            QLocale.system().language() == QLocale.Language.Korean else 'en')
        set_language(os.environ.get('MONITOR_FOCUS_LANGUAGE') or startup_settings.get('language',default_language))
        self.setWindowTitle('Monitor Focus')
        self.resize(520,490)
        self.setMinimumSize(490,460)
        self.setStyleSheet(STYLE)
        self.setWindowIcon(app_icon())
        self.quitting = False
        self.tray = None
        self.pending_session = None
        self.last_error = None
        self.worker = None
        self.model = None
        self.mode = None
        self.waiting_for_retry = False
        self.tracking_reason = '카메라 입력 대기'
        self.pending = None
        self.candidate_model = None
        self.store = ProfileStore(DATA / 'profiles')
        self.dwell = Dwell()
        self.last_observation = 0.0
        self.last_diagnostic_save = 0.0
        self.dimmed_active = None
        self.focus_depth = FocusDepth()
        self.face_absence = FaceAbsence()
        self.locked_face_loss = LockedFaceLoss()
        self.face_loss_holding = False
        self.indicator_loss_seconds = None
        self.absence_active = False
        self.last_animation = time.monotonic()
        self.monitors = self.get_monitors()
        self.signature = layout_signature(self.monitors)
        self.target = Target()
        self.target.cancelled.connect(self.cancel)
        self.target.retry_requested.connect(self.retry_target)
        self.indicator = FocusIndicator()
        self.indicator_monitor = None
        self.indicator_tracking = False
        box = QVBoxLayout()
        box.addWidget(QLabel('언어 / Language'))
        self.language_select = QComboBox()
        self.language_select.translate_items = False
        self.language_select.addItem('한국어','ko')
        self.language_select.addItem('English','en')
        from i18n import language
        self.language_select.setCurrentIndex(self.language_select.findData(language()))
        box.addWidget(self.language_select)
        box.addWidget(QLabel('추정 방식 (프로필마다 별도 보정)'))
        self.engine = QComboBox()
        self.engine.addItem('얼굴 중심 Kalman + 선택적 눈 측정', FUSION_VERSION)
        self.engine.addItem('3D 얼굴·안구 기하 복원 (실험)', VERSION)
        self.engine.addItem('기존 얼굴 자세 + 2D 홍채', 'facemesh-pose-iris-1')
        box.addWidget(self.engine)
        box.addWidget(QLabel('보정 프로필 (카메라 위치가 달라지면 새 프로필 사용)'))
        self.profile_select = QComboBox()
        self.profile_select.translate_items = False
        entries = self.store.list()
        if not entries:
            key = self.store.create(tr('기본 프로필'))
            # Preserve the legacy model, but never invent missing training samples.
            try:
                legacy = json.loads((DATA / 'calibration.json').read_text(encoding='utf-8'))
                if legacy['layout'] == self.signature:
                    p = self.store.load(key)
                    p['context'] = self.context(legacy['camera'])
                    p['context']['features'] = 'facemesh-pose-iris-1'
                    p['context'].pop('capture_request', None)
                    p['model'] = legacy['model']
                    self.store.save(key, p)
            except (OSError, ValueError, KeyError, TypeError):
                pass
            entries = self.store.list()
        new_profile_key = None
        if not any((self.store.load(k).get('context') or {}).get('features') == FUSION_VERSION or
                   self.store.load(k).get('engine') == FUSION_VERSION for k, _ in entries):
            new_profile_key = self.store.create(tr('얼굴 중심 Kalman 프로필'))
            p = self.store.load(new_profile_key)
            p['engine'] = FUSION_VERSION
            self.store.save(new_profile_key, p)
            entries = self.store.list()
        for key, name in entries:
            self.profile_select.addItem(name, key)
        try:
            index = self.profile_select.findData((DATA / 'active-profile.txt').read_text().strip())
            if index >= 0:
                self.profile_select.setCurrentIndex(index)
        except OSError:
            pass
        if new_profile_key:
            self.profile_select.setCurrentIndex(self.profile_select.findData(new_profile_key))
            (DATA / 'active-profile.txt').write_text(new_profile_key)
        box.addWidget(self.profile_select)
        self.new_profile = QPushButton('새 프로필 만들기')
        self.new_profile.clicked.connect(self.create_profile)
        box.addWidget(self.new_profile)
        self.profile_info = QLabel()
        self.profile_info.setWordWrap(True)
        box.addWidget(self.profile_info)
        self.info = QLabel('\n'.join(f'{m.index+1}: {m.name}  {m.rect.to_list()}' for m in self.monitors))
        box.addWidget(self.info)
        self.overlays = [Dimmer(m.rect) for m in self.monitors]
        box.addWidget(QLabel('카메라 번호 (기본 0). 영상은 저장하지 않습니다.'))
        self.camera_index = QSpinBox()
        self.camera_index.setRange(0, 9)
        box.addWidget(self.camera_index)
        try:
            settings = json.loads((DATA / 'settings.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            settings = {}
        box.addWidget(QLabel('카메라 영상 회전 (중단 후 변경)'))
        self.camera_rotation = QComboBox()
        for label,degrees in [('회전 없음',0),('오른쪽으로 90°',90),('180°',180),('왼쪽으로 90°',270)]:
            self.camera_rotation.addItem(label,degrees)
        self.camera_rotation.setCurrentIndex(max(0,self.camera_rotation.findData(settings.get('camera_rotation',0))))
        box.addWidget(self.camera_rotation)
        box.addWidget(QLabel('실시간 얼굴 모니터링에서 얼굴이 똑바로 보이도록 선택하세요. 회전을 바꾸면 새 프로필에서 재보정해 주세요.'))
        box.addWidget(QLabel('한 화면을 연속해서 바라본 뒤 디밍할 시간 (초)'))
        self.hold_time = QDoubleSpinBox()
        self.hold_time.setRange(0.5, 60)
        self.hold_time.setSingleStep(0.5)
        self.hold_time.setValue(settings.get('hold_seconds', 3.0))
        box.addWidget(self.hold_time)
        box.addWidget(QLabel('깜빡임·짧은 인식 공백 허용 시간 (초)'))
        self.gap_time = QDoubleSpinBox()
        self.gap_time.setRange(0.2, 2.0)
        self.gap_time.setSingleStep(0.1)
        self.gap_time.setValue(settings.get('gap_seconds', 0.7))
        box.addWidget(self.gap_time)
        box.addWidget(QLabel('최대 어둡기 (검은 오버레이 %)'))
        self.strength = QSpinBox()
        self.strength.setRange(10, 90)
        self.strength.setValue(settings.get('strength', 60))
        box.addWidget(self.strength)
        box.addWidget(QLabel('최대 어둡기까지 집중할 시간 (디밍 시작 후 초)'))
        self.focus_ramp = QDoubleSpinBox()
        self.focus_ramp.setRange(1,300)
        self.focus_ramp.setValue(settings.get('focus_ramp_seconds',30.))
        box.addWidget(self.focus_ramp)
        box.addWidget(QLabel('밝음→최대 어둡기 전환 시간 (초 · 복원은 2배 빠름)'))
        self.fade_time = QDoubleSpinBox()
        self.fade_time.setRange(.2,10.)
        self.fade_time.setSingleStep(.2)
        self.fade_time.setValue(settings.get('fade_seconds',1.6))
        box.addWidget(self.fade_time)
        box.addWidget(QLabel('얼굴이 안 보일 때 전체 디밍까지 대기 시간 (초)'))
        self.absence_delay = QDoubleSpinBox()
        self.absence_delay.setRange(1,600)
        self.absence_delay.setValue(settings.get('absence_delay_seconds',5.))
        box.addWidget(self.absence_delay)
        box.addWidget(QLabel('집중 중 얼굴 손실 유지·경고 시간 (초 · 0은 비활성)'))
        self.face_loss_delay = QDoubleSpinBox()
        self.face_loss_delay.setRange(0,300)
        self.face_loss_delay.setValue(settings.get('face_loss_hold_seconds',30.))
        box.addWidget(self.face_loss_delay)
        self.face_loss_delay.valueChanged.connect(self.face_loss_settings_changed)
        box.addWidget(QLabel('화면 전환 민감도 (9점 경계 보정 후 적용)'))
        self.transition_sensitivity = QComboBox()
        self.transition_sensitivity.addItem('낮음 · 집중을 오래 유지','low')
        self.transition_sensitivity.addItem('보통','normal')
        self.transition_sensitivity.addItem('높음 · 좁은 경계 버퍼','high')
        self.transition_sensitivity.setCurrentIndex(max(0,self.transition_sensitivity.findData(
            settings.get('transition_sensitivity','normal'))))
        box.addWidget(self.transition_sensitivity)
        self.indicator_enabled = QCheckBox('집중 상태 표시')
        self.indicator_enabled.setChecked(settings.get('indicator_enabled',True))
        box.addWidget(self.indicator_enabled)
        box.addWidget(QLabel('집중 표시 형태'))
        self.indicator_mode = QComboBox()
        for label,value in [('화면 전체 테두리','outline'),('상단만','top'),('하단만','bottom')]:
            self.indicator_mode.addItem(label,value)
        self.indicator_mode.setCurrentIndex(max(0,self.indicator_mode.findData(settings.get('indicator_mode','outline'))))
        box.addWidget(self.indicator_mode)
        self.indicator_color = settings.get('indicator_color','#8ce5c5')
        if not QColor(self.indicator_color).isValid(): self.indicator_color = '#8ce5c5'
        self.indicator_color_button = QPushButton('상태 선 색상 선택')
        self.indicator_color_button.setStyleSheet(f'border-left: 8px solid {QColor(self.indicator_color).name()};')
        self.indicator_color_button.clicked.connect(self.choose_indicator_color)
        box.addWidget(self.indicator_color_button)
        self.indicator_warning_color = settings.get('indicator_warning_color','#ff4545')
        if not QColor(self.indicator_warning_color).isValid(): self.indicator_warning_color = '#ff4545'
        self.indicator_warning_color_button = QPushButton('집중 해제 직전 색상 선택')
        self.indicator_warning_color_button.setStyleSheet(f'border-left: 8px solid {self.indicator_warning_color};')
        self.indicator_warning_color_button.clicked.connect(self.choose_indicator_warning_color)
        box.addWidget(self.indicator_warning_color_button)
        box.addWidget(QLabel('상태 선 최대 길이 (px)'))
        self.indicator_width = QSpinBox()
        self.indicator_width.setRange(80,1200)
        self.indicator_width.setValue(settings.get('indicator_width',300))
        self.indicator_width.setEnabled(self.indicator_mode.currentData()!='outline')
        box.addWidget(self.indicator_width)
        box.addWidget(QLabel('상태 선 두께 (px)'))
        self.indicator_thickness = QSpinBox()
        self.indicator_thickness.setRange(1,12)
        self.indicator_thickness.setValue(settings.get('indicator_thickness',3))
        box.addWidget(self.indicator_thickness)
        box.addWidget(QLabel('화면 가장자리와의 간격 (px · 0은 밀착)'))
        self.indicator_inset = QSpinBox()
        self.indicator_inset.setRange(0,100)
        self.indicator_inset.setValue(settings.get('indicator_inset',0))
        box.addWidget(self.indicator_inset)
        box.addWidget(QLabel('상태 선 불투명도 (%)'))
        self.indicator_opacity = QSpinBox()
        self.indicator_opacity.setRange(10,100)
        self.indicator_opacity.setValue(settings.get('indicator_opacity',60))
        box.addWidget(self.indicator_opacity)
        self.indicator_shake = QCheckBox('추적 손실 시 안쪽 빛 파동')
        self.indicator_shake.setChecked(settings.get('indicator_shake',True))
        box.addWidget(self.indicator_shake)
        for control in (self.indicator_width,self.indicator_thickness,self.indicator_opacity,self.indicator_inset):
            control.valueChanged.connect(self.indicator_settings_changed)
        self.indicator_enabled.toggled.connect(self.indicator_settings_changed)
        self.indicator_shake.toggled.connect(self.indicator_settings_changed)
        self.indicator_mode.currentIndexChanged.connect(self.indicator_settings_changed)
        self.enabled = QCheckBox('자동 디밍 사용 (다른 화면·판단 불가 시 전체 복원)')
        box.addWidget(self.enabled)
        restore = QPushButton('전체 복원 및 자동 디밍 끄기')
        restore.clicked.connect(lambda: self.enabled.setChecked(False))
        box.addWidget(restore)
        for control in (self.hold_time, self.strength, self.gap_time,self.focus_ramp,self.fade_time,self.absence_delay):
            control.valueChanged.connect(self.settings_changed)
        self.enabled.toggled.connect(self.reset_dimming)
        self.transition_sensitivity.currentIndexChanged.connect(self.settings_changed)
        self.dwell = Dwell(self.hold_time.value(), self.gap_time.value())
        self.status = QLabel('카메라 시작 → 보정 → 별도 검증 순서로 진행하세요.')
        self.status.setWordWrap(True)
        box.addWidget(self.status)
        self.monitor_enabled = QCheckBox('실시간 3D 얼굴 방향 모니터링 켜기')
        box.addWidget(self.monitor_enabled)
        self.live_monitor = LiveMonitor()
        self.live_monitor.hide()
        self.monitor_enabled.toggled.connect(self.toggle_monitor)
        controls = QWidget()
        controls.setLayout(box)
        for label in controls.findChildren(QLabel):
            label.setWordWrap(True)
        scroll = SettingsScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(controls)
        scroll.setMinimumWidth(420)
        host = QWidget()
        layout = QHBoxLayout(host)
        layout.addWidget(scroll,1)
        layout.addWidget(self.live_monitor,1)
        self.settings_window = QDialog(self)
        self.settings_window.setWindowTitle('Monitor Focus · 설정')
        self.settings_window.setStyleSheet(STYLE)
        self.settings_window.resize(640,820)
        settings_layout = QVBoxLayout(self.settings_window)
        settings_layout.addWidget(host)
        self.settings_window.finished.connect(self.settings_closed)
        self.dashboard = Dashboard(self.monitors)
        self.dashboard.start.clicked.connect(self.toggle_operation)
        self.dashboard.calibrate.clicked.connect(lambda: self.request_session('calibrate'))
        self.dashboard.validate.clicked.connect(lambda: self.request_session('validate'))
        self.dashboard.settings.clicked.connect(self.open_settings)
        self.setCentralWidget(self.dashboard)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.advance)
        self.timer.start(50)
        self.animation_timer = QTimer(self)
        self.animation_timer.timeout.connect(self.animate_dimming)
        self.animation_timer.start(20)
        QApplication.instance().screenAdded.connect(lambda _: self.layout_changed())
        QApplication.instance().screenRemoved.connect(lambda _: self.layout_changed())
        for screen in QApplication.screens():
            screen.geometryChanged.connect(lambda _: self.layout_changed())
        self.sync_profile_engine()
        self.load()
        self.profile_select.currentIndexChanged.connect(self.profile_changed)
        self.camera_index.valueChanged.connect(self.profile_changed)
        self.camera_rotation.currentIndexChanged.connect(self.rotation_changed)
        self.engine.currentIndexChanged.connect(self.profile_changed)
        self.language_select.currentIndexChanged.connect(self.change_language)
        if enable_tray and QSystemTrayIcon.isSystemTrayAvailable():
            QApplication.instance().setQuitOnLastWindowClosed(False)
            self.create_tray()
        elif enable_tray:
            self.dashboard.footer.setText('창을 닫으면 프로그램이 종료됩니다.')
        self.sync_dashboard()

    def open_settings(self):
        self.settings_window.show()
        self.settings_window.raise_()
        self.settings_window.activateWindow()

    def change_language(self, *_):
        set_language(self.language_select.currentData())
        retranslate(self)
        self.dashboard.settings.setToolTip(tr('설정'))
        self.dashboard.settings.setAccessibleName(tr('설정 열기'))
        if self.tray:
            for action,source in self.tray_labels:
                action.setText(tr(source))
        self.target.update()
        self.live_monitor.update()
        self.sync_dashboard()
        self.save_settings()

    def settings_closed(self, *_):
        self.monitor_enabled.setChecked(False)

    def show_window(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def create_tray(self):
        self.tray = QSystemTrayIcon(app_icon(),self)
        menu = QMenu(self)
        open_action = menu.addAction(tr('열기'),self.show_window)
        self.tray_toggle = menu.addAction(tr('작동 시작'),self.toggle_operation)
        settings_action = menu.addAction(tr('설정'),self.open_settings)
        menu.addSeparator()
        quit_action = menu.addAction(tr('종료'),self.request_quit)
        self.tray_labels = [(open_action,'열기'),(settings_action,'설정'),(quit_action,'종료')]
        self.tray.setContextMenu(menu)
        self.tray_menu = menu
        self.tray.activated.connect(self.tray_activated)
        self.tray.setToolTip(tr('Monitor Focus · 대기 중'))
        self.tray.show()

    def tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_window()

    def toggle_operation(self):
        if self.worker is not None:
            self.enabled.setChecked(False)
            self.stop()
        else:
            self.enabled.setChecked(True)
            self.start()

    def request_session(self, mode):
        if self.mode or self.pending_session:
            return
        if mode == 'validate' and self.model is None:
            self.dashboard.message.setText('먼저 재보정으로 화면을 연결해 주세요.')
            self.dashboard.pill.setText('CALIBRATE FIRST')
            return
        if self.worker is None:
            self.pending_session = mode
            self.enabled.setChecked(True)
            self.start()
        elif not self.worker.isInterruptionRequested():
            self.begin(mode)
        self.sync_dashboard()

    def sync_dashboard(self):
        if not hasattr(self,'dashboard'):
            return
        running = self.worker is not None
        stopping = running and getattr(self.worker,'isInterruptionRequested',lambda: False)()
        self.dashboard.start.setText('STOP' if running else 'LOCK IN')
        self.dashboard.start.setEnabled(not stopping)
        self.dashboard.start.setProperty('running',running)
        self.dashboard.start.style().unpolish(self.dashboard.start)
        self.dashboard.start.style().polish(self.dashboard.start)
        busy = self.mode is not None or self.pending_session is not None or stopping
        self.dashboard.calibrate.setEnabled(not busy)
        self.dashboard.validate.setEnabled(not busy)
        state = ('카메라 확인 필요' if self.last_error else '중단 중' if stopping else
                 '재보정 중' if self.mode == 'calibrate' else
                 '검증 중' if self.mode else '준비 중' if self.pending_session else
                 '자리 비움' if running and self.absence_active else '작동 중' if running else '대기 중')
        code = ('CHECK CAMERA' if self.last_error else 'STOPPING' if stopping else
                'CALIBRATING' if self.mode=='calibrate' else 'VERIFYING' if self.mode else
                'STARTING' if self.pending_session else 'AWAY' if running and self.absence_active else
                'CALIBRATE FIRST' if running and self.model is None else
                'LOCKED IN' if running and self.dashboard.map.locked else 'FOCUSING' if running else 'READY')
        self.dashboard.pill.setText(code)
        self.dashboard.summary.setText(f'화면 {len(self.monitors)}개 · '+('보정됨' if self.model else '보정 필요'))
        if self.last_error:
            self.dashboard.message.setText('카메라를 확인한 뒤 다시 시작해 주세요. 자세한 내용은 설정에서 볼 수 있습니다.')
        elif self.mode:
            self.dashboard.message.setText('화면에 표시되는 점을 자연스럽게 바라봐 주세요.')
        elif not running:
            self.dashboard.message.setText(
                '새 경계 버퍼를 사용하려면 한 번 재보정해 주세요.'
                if self.model and self.engine.currentData()==FUSION_VERSION and not isinstance(self.model,BoundaryModel)
                else '작동 시작을 눌러 집중을 시작하세요.' if self.model else '재보정으로 화면을 먼저 연결해 주세요.')
        elif not self.model:
            self.dashboard.message.setText('화면 연결이 필요합니다. 재보정을 진행해 주세요.')
        else:
            self.dashboard.message.setText('시선을 확인하고 있습니다.')
        if not running or self.mode or self.pending_session:
            self.dashboard.map.set_preview()
        if self.tray:
            self.tray_toggle.setText(tr('작동 중단' if running else '작동 시작'))
            self.tray_toggle.setEnabled(not stopping)
            self.tray.setIcon(app_icon(running))
            self.tray.setToolTip(tr(f'Monitor Focus · {state}'))

    def request_quit(self):
        self.quitting = True
        self.close()

    def context(self, camera=None):
        context = {'layout': self.signature,
                'screens': [m.name for m in self.monitors],
                'camera': self.camera_index.value() if camera is None else camera,
                'features': self.engine.currentData()}
        if self.engine.currentData() in (VERSION,FUSION_VERSION):
            context['capture_request'] = [1280, 720]
        rotation = self.camera_rotation.currentData() if hasattr(self,'camera_rotation') else 0
        if rotation:
            context['camera_rotation'] = rotation
        return context

    def rotation_changed(self,*_):
        self.profile_changed()
        self.save_settings()

    def create_profile(self):
        name, ok = QInputDialog.getText(self, tr('새 프로필'), tr('프로필 이름 (예: 집 책상)'))
        if ok and name.strip():
            key = self.store.create(name.strip())
            p = self.store.load(key)
            p['engine'] = self.engine.currentData()
            self.store.save(key,p)
            self.profile_select.addItem(name.strip(), key)
            self.profile_select.setCurrentIndex(self.profile_select.count()-1)

    def profile_changed(self, *_):
        self.cancel()
        if self.sender() is self.profile_select:
            self.sync_profile_engine()
        self.load()
        DATA.mkdir(parents=True,exist_ok=True)
        (DATA / 'active-profile.txt').write_text(self.profile_select.currentData())
        self.sync_dashboard()

    def sync_profile_engine(self):
        profile = self.store.load(self.profile_select.currentData())
        context = profile.get('context') or {}
        if self.worker is None and 'camera' in context:
            self.camera_index.blockSignals(True)
            self.camera_index.setValue(context['camera'])
            self.camera_index.blockSignals(False)
            self.camera_rotation.blockSignals(True)
            self.camera_rotation.setCurrentIndex(max(0,self.camera_rotation.findData(context.get('camera_rotation',0))))
            self.camera_rotation.blockSignals(False)
        version = (profile.get('context') or {}).get('features', profile.get('engine'))
        index = self.engine.findData(version)
        if index >= 0:
            self.engine.blockSignals(True)
            self.engine.setCurrentIndex(index)
            self.engine.blockSignals(False)

    def refresh_profile_info(self):
        p = self.profile
        accepted_score = p.get('accepted_score') or (p.get('mapping_upgrade') or {}).get('after')
        suffix = '' if p['context'] in (None, self.context()) else ' | 현재 카메라·배치와 다름: 새 프로필을 만드세요'
        self.profile_info.setText(f"채택 누적 {len(p['sessions'])}회 / 완료 시도 {p['attempts']}회" +
            (' | 기존 보정 모델 있음 (원본 학습 데이터 없음)' if p['model'] and not p['sessions'] else '') +
            (f" | 모니터 연결 검증 {accepted_score['accuracy']:.1%}"
             if accepted_score else '') +
            (' | 9점 경계 버퍼 활성' if isinstance(self.model,BoundaryModel) else
             ' | 새 경계 버퍼는 9점 재보정이 필요합니다.') + suffix)
        self.transition_sensitivity.setEnabled(isinstance(self.model,BoundaryModel))

    def set_profile_locked(self, locked):
        locked = locked or (self.worker is not None and self.worker.isRunning())
        self.profile_select.setEnabled(not locked)
        self.new_profile.setEnabled(not locked)
        self.engine.setEnabled(not locked)
        self.camera_rotation.setEnabled(not locked)

    def get_monitors(self):
        return [Monitor(i, s.name(), Rect(s.geometry().x(), s.geometry().y(),
                s.geometry().width(), s.geometry().height()))
                for i, s in enumerate(QApplication.screens())]

    def layout_changed(self):
        self.cancel()
        self.model = None
        self.monitors = self.get_monitors()
        for overlay in self.overlays:
            overlay.close()
        self.overlays = [Dimmer(m.rect) for m in self.monitors]
        self.signature = layout_signature(self.monitors)
        self.info.setText('\n'.join(f'{m.index+1}: {m.name}  {m.rect.to_list()}' for m in self.monitors))
        self.status.setText('모니터 배치가 바뀌었습니다. 다시 보정하세요.')
        self.load()
        self.dashboard.map.monitors = self.monitors
        self.dashboard.map.active = None
        self.dashboard.map.update()
        self.sync_dashboard()

    def reset_dimming(self, *_, immediate=False):
        self.dwell = self.make_focus_controller()
        self.face_absence = FaceAbsence()
        self.locked_face_loss = LockedFaceLoss()
        self.face_loss_holding = False
        self.indicator_loss_seconds = None
        self.apply_dimming(None,immediate=immediate)
        if hasattr(self,'dashboard'):
            self.dashboard.map.set_preview()
            self.dashboard.message.hide()
            self.dashboard.pill.setStyleSheet('')

    def make_focus_controller(self):
        cls = BoundaryFocus if isinstance(self.model,BoundaryModel) else Dwell
        return cls(self.hold_time.value(),self.gap_time.value())

    def settings_changed(self, *_):
        self.reset_dimming()
        self.save_settings()

    def choose_indicator_color(self):
        color = QColorDialog.getColor(QColor(self.indicator_color),self.settings_window,tr('상태 선 색상 선택'))
        if color.isValid():
            self.indicator_color = color.name()
            self.indicator_settings_changed()

    def indicator_settings_changed(self,*_):
        self.indicator_color_button.setStyleSheet(f'border-left: 8px solid {QColor(self.indicator_color).name()};')
        self.indicator_warning_color_button.setStyleSheet(f'border-left: 8px solid {QColor(self.indicator_warning_color).name()};')
        self.indicator_width.setEnabled(self.indicator_mode.currentData()!='outline')
        self.save_settings()
        self.update_indicator(time.monotonic())

    def choose_indicator_warning_color(self):
        color = QColorDialog.getColor(QColor(self.indicator_warning_color),self.settings_window,tr('집중 해제 직전 색상 선택'))
        if color.isValid():
            self.indicator_warning_color = color.name()
            self.indicator_settings_changed()

    def face_loss_settings_changed(self,*_):
        self.save_settings()

    def save_settings(self):
        DATA.mkdir(parents=True,exist_ok=True)
        (DATA / 'settings.json').write_text(json.dumps({
            'hold_seconds': self.hold_time.value(), 'strength': self.strength.value(),
            'gap_seconds': self.gap_time.value(),
            'focus_ramp_seconds':self.focus_ramp.value(),'fade_seconds':self.fade_time.value(),
            'language':self.language_select.currentData(),
            'camera_rotation':self.camera_rotation.currentData(),
            'absence_delay_seconds':self.absence_delay.value(),
            'transition_sensitivity':self.transition_sensitivity.currentData(),
            'indicator_enabled':self.indicator_enabled.isChecked(),'indicator_color':self.indicator_color,
            'indicator_width':self.indicator_width.value(),'indicator_thickness':self.indicator_thickness.value(),
            'indicator_opacity':self.indicator_opacity.value(),'indicator_shake':self.indicator_shake.isChecked(),
            'indicator_mode':self.indicator_mode.currentData(),'indicator_warning_color':self.indicator_warning_color,
            'indicator_inset':self.indicator_inset.value(),
            'face_loss_hold_seconds':self.face_loss_delay.value()
        }), encoding='utf-8')

    def apply_dimming(self, active, now=None, valid=True, immediate=False, absent=False):
        now = time.monotonic() if now is None else now
        # Loss warnings must never enter the release/away brightness paths.
        if self.face_loss_holding and self.enabled.isChecked() and self.dimmed_active is not None:
            self.focus_depth.update(self.dimmed_active,now,self.focus_ramp.value(),False)
            for overlay in self.overlays:
                overlay.set_darkness(overlay.fader.current,immediate=True)
            return
        changed_absence = self.absence_active != absent
        self.absence_active = absent
        self.dimmed_active = active
        fraction = self.focus_depth.update(active,now,self.focus_ramp.value(),valid)
        if absent:
            fraction = 1.
        darkness = self.strength.value()/100*fraction
        for index, overlay in enumerate(self.overlays):
            if (isinstance(self.model,BoundaryModel) or self.face_loss_holding) and active is not None and not valid and not absent:
                overlay.set_darkness(overlay.fader.current,immediate=True)
            else:
                overlay.set_darkness(0 if not absent and (active is None or index == active) else darkness,immediate)
        if changed_absence:
            self.sync_dashboard()

    def animate_dimming(self):
        now = time.monotonic()
        dt = max(0.,now-self.last_animation)
        self.last_animation = now
        for overlay in self.overlays:
            overlay.animate(dt,self.strength.value()/100,self.fade_time.value())
        started = (self.enabled.isChecked() and not self.absence_active and self.dimmed_active is not None and
                   self.dashboard.map.locked and self.dashboard.map.active==self.dimmed_active and
                   any(i!=self.dimmed_active and o.isVisible() and o.windowOpacity()>0 for i,o in enumerate(self.overlays)))
        self.dashboard.map.set_dimming_started(started)
        self.dashboard.map.animate(dt)
        self.update_indicator(now)

    def update_indicator(self,now):
        if (not self.indicator_enabled.isChecked() or not self.enabled.isChecked() or
                self.worker is None or self.mode or self.pending_session or self.absence_active):
            self.indicator.clear()
            return
        monitor = next((m for m in self.monitors if m.index==self.indicator_monitor),None)
        if monitor is None:
            self.indicator.clear()
            return
        values = [o.fader.current for i,o in enumerate(self.overlays) if i!=monitor.index]
        ratio = (max(values,default=0.)/max(.01,self.strength.value()/100)
                 if self.dimmed_active==monitor.index else 0.)
        valid = self.indicator_tracking and now-self.last_observation<=.4
        self.indicator.configure(self.indicator_color,self.indicator_width.value(),
            self.indicator_thickness.value(),self.indicator_opacity.value()/100,self.indicator_shake.isChecked(),
            self.indicator_mode.currentData(),self.indicator_warning_color,self.indicator_inset.value())
        self.indicator.display(monitor,valid,now,ratio,self.indicator_loss_seconds,self.face_loss_holding)

    def update_focus_preview(self,guess,active,now,absent=False):
        if absent:
            self.dashboard.map.set_preview()
            self.dashboard.pill.setText('AWAY')
        elif self.model is None:
            self.dashboard.map.set_preview()
            self.dashboard.pill.setText('CALIBRATE FIRST')
        elif active is not None:
            self.dashboard.map.set_preview(active,1.,locked=True)
            self.dashboard.pill.setText('LOCKED IN')
        elif guess is not None:
            elapsed = (self.dwell.elapsed if isinstance(self.dwell,BoundaryFocus)
                       else max(0.,now-self.dwell.since))
            self.dashboard.map.set_preview(guess,elapsed/self.hold_time.value())
            self.dashboard.pill.setText('FOCUSING')
        else:
            if self.dwell.candidate is None:
                self.dashboard.map.set_preview()
            self.dashboard.pill.setText('FOCUSING')

        warning = self.face_loss_holding
        self.dashboard.message.setVisible(warning)
        if warning:
            remaining = max(0.,self.face_loss_delay.value()-(now-self.locked_face_loss.started))
            self.dashboard.pill.setText(tr('추적 유실 · 디밍 유지')+f' {remaining:.0f}s')
            self.dashboard.pill.setStyleSheet('color: #ffd28c; background: #493b28;')
            self.dashboard.message.setText(tr('자세를 조정해 주세요 · 기존 디밍을 유지하고 있습니다.'))
        else:
            self.dashboard.pill.setStyleSheet('')
        if self.tray:
            self.tray.setToolTip('Monitor Focus · '+self.dashboard.pill.text())

    def load(self):
        self.model = None
        try:
            self.profile = self.store.load(self.profile_select.currentData())
            if self.profile['context'] == self.context() and self.profile['model']:
                self.model = model_from_dict(self.profile['model'])
                if self.engine.currentData() == FUSION_VERSION:
                    upgraded = upgrade_direction_mapping(self.profile,self.monitors)
                    if upgraded is not self.profile:
                        self.store.save(self.profile_select.currentData(),upgraded)
                        self.profile = upgraded
                self.model = model_from_dict(self.profile['model'])
                self.status.setText('저장된 보정을 불러왔습니다. 카메라 위치·자세가 바뀌었다면 다시 보정하세요.')
            self.refresh_profile_info()
            self.reset_dimming()
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def toggle_monitor(self, enabled):
        self.live_monitor.setVisible(enabled)
        if not enabled:
            self.live_monitor.clear()
        if self.worker:
            if enabled:
                self.worker.monitor_enabled.set()
            else:
                self.worker.monitor_enabled.clear()
        if hasattr(self,'settings_window'):
            self.settings_window.resize(1150 if enabled else 640,850)

    def update_monitor(self, packet):
        if (self.monitor_enabled.isChecked() and
                (self.worker is None or not self.worker.isInterruptionRequested())):
            self.live_monitor.set_packet(packet)

    def start(self):
        if self.worker is not None:
            return
        self.last_error = None
        self.model = None
        self.reset_dimming()
        self.load()
        self.camera_index.setEnabled(False)
        self.live_monitor.clear()
        self.worker = Camera(self.camera_index.value(), self.engine.currentData() == VERSION,
                             self.engine.currentData() == FUSION_VERSION,self.camera_rotation.currentData())
        self.worker.result.connect(self.observe)
        self.worker.diagnostic.connect(self.set_tracking_reason)
        self.worker.monitor.connect(self.update_monitor)
        if self.monitor_enabled.isChecked():
            self.worker.monitor_enabled.set()
        self.worker.error.connect(self.failed)
        self.worker.finished.connect(self.finished)
        self.worker.start()
        self.set_profile_locked(True)
        self.status.setText('카메라 초기화 중…')
        self.sync_dashboard()

    def set_tracking_reason(self, reason):
        self.tracking_reason = reason

    def failed(self, message):
        self.indicator.clear()
        self.cancel()
        self.reset_dimming(immediate=True)
        self.status.setText(message)
        self.last_error = message
        self.enabled.setChecked(False)
        self.sync_dashboard()

    def finished(self):
        self.indicator.clear()
        self.indicator_monitor = None
        self.live_monitor.clear()
        self.reset_dimming(immediate=True)
        self.worker = None
        self.set_profile_locked(False)
        self.camera_index.setEnabled(True)
        self.pending_session = None
        self.sync_dashboard()
        if self.quitting:
            QTimer.singleShot(0,self.close)

    def stop(self):
        self.indicator.clear()
        self.indicator_monitor = None
        self.live_monitor.clear()
        if self.worker:
            self.worker.monitor_enabled.clear()
        self.cancel()
        self.pending_session = None
        self.enabled.setChecked(False)
        self.reset_dimming(immediate=True)
        if self.worker:
            self.worker.requestInterruption()
        self.status.setText('카메라 중지 요청됨')
        self.sync_dashboard()

    def begin(self, mode):
        if not self.worker or not self.worker.isRunning():
            self.status.setText('먼저 카메라를 시작하세요.')
            return
        if mode == 'validate' and self.model is None:
            self.status.setText('먼저 보정을 완료하세요.')
            return
        if self.mode:
            return
        if self.profile['context'] not in (None, self.context()):
            self.status.setText('이 프로필의 카메라·배치가 다릅니다. 새 프로필을 만드세요.')
            return
        self.reset_dimming()
        self.set_profile_locked(True)
        points = [(0.5,0.5),(0.18,0.18),(0.82,0.18),(0.18,0.82),(0.82,0.82)]
        if mode=='calibrate' and self.engine.currentData()==FUSION_VERSION:
            points = [(.5,.5),(.03,.03),(.5,.03),(.97,.03),(.97,.5),
                      (.97,.97),(.5,.97),(.03,.97),(.03,.5)]
        if mode in ('validate', 'candidate_validate'):
            points = ([(.5,.5),(.2,.3),(.8,.3),(.2,.7),(.8,.7)]
                      if self.engine.currentData()==FUSION_VERSION else
                      [(0.32,0.4),(0.68,0.6),(0.5,0.5)])
        self.tasks = [(m,p) for m in self.monitors for p in points]
        if mode == 'validate':
            random.Random(42).shuffle(self.tasks)
        self.mode, self.task_index = mode, -1
        self.samples, self.targets, self.rows = [], [], []
        self.next_target()

    def next_target(self):
        self.task_index += 1
        if self.task_index >= len(self.tasks):
            self.complete()
            return
        m, point = self.tasks[self.task_index]
        r = m.rect
        self.target.setGeometry(r.x, r.y, r.w, r.h)
        self.target.point = point
        label = '재보정' if self.mode == 'calibrate' else '정확도 검증'
        self.target.message = f'{label}: 모니터 {m.index+1} / {self.task_index+1} / {len(self.tasks)}'
        self.target.show()
        self.target.activateWindow()
        self.target.setFocus()
        self.target.update()
        self.sample_offset = len(self.samples)
        self.target_offset = len(self.targets)
        self.row_offset = len(self.rows)
        self.start_target_capture()
        self.sync_dashboard()

    def start_target_capture(self):
        self.started = time.monotonic()
        self.point_count = 0
        self.point_failures = {}
        self.waiting_for_retry = False
        self.target.detail = '유효 표본 수집 중…'
        self.target.update()

    def retry_target(self):
        if not self.mode or not self.waiting_for_retry:
            return
        del self.samples[self.sample_offset:]
        del self.targets[self.target_offset:]
        del self.rows[self.row_offset:]
        self.start_target_capture()

    def pause_target(self):
        self.waiting_for_retry = True
        m, point = self.tasks[self.task_index]
        reasons = sorted(self.point_failures.items(), key=lambda item: -item[1])
        reason = reasons[0][0] if reasons else '카메라 입력 부족'
        self.target.detail = f'표본 부족 ({self.point_count}/12): {reason} | Space: 이 점 재시도 / Esc: 취소'
        self.target.update()
        self.status.setText(self.target.detail)
        DATA.mkdir(parents=True,exist_ok=True)
        report = {'mode':self.mode, 'monitor':m.index+1, 'point':list(point),
                  'valid_frames':self.point_count, 'reasons':self.point_failures,
                  'frame_size':getattr(self, 'last_frame_size', None),
                  'profile':self.profile_select.currentData(), 'engine':self.engine.currentData()}
        try:
            (DATA / 'calibration-diagnostics.json').write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        except OSError:
            pass  # Diagnostics must not discard a calibration in progress.

    def advance(self):
        if time.monotonic() - self.last_observation > self.gap_time.value():
            self.reset_dimming()
            self.live_monitor.clear()
            if self.worker is not None and not self.mode:
                self.dashboard.pill.setText('FOCUSING')
        if self.mode and not self.waiting_for_retry and time.monotonic() - self.started >= 3.5:
            if self.point_count < 12:
                if time.monotonic() - self.started >= 10:
                    self.pause_target()
            else:
                self.next_target()

    def classify(self, features):
        return predict_monitor(self.model, features, self.monitors)

    def observe(self, obs):
        if self.worker is not None and self.worker.isInterruptionRequested():
            self.reset_dimming()
            return
        now = time.monotonic()
        if now - obs.timestamp > 0.6:
            if self.dwell.active is None or self.mode or not self.enabled.isChecked():
                self.reset_dimming()
                return
            # A delayed camera frame is tracking loss, not an instruction to unlock.
            obs = replace(obs,timestamp=now,face_count=0,features=None,quality=0.,blink=False,blind=True)
        self.last_observation = obs.timestamp
        self.last_frame_size = obs.frame_size
        if self.pending_session is not None:
            mode,self.pending_session = self.pending_session,None
            self.begin(mode)
            self.sync_dashboard()
        mapping = diagnose_monitor(self.model,obs.features if obs.usable else None,self.monitors,
                                   self.transition_sensitivity.currentData())
        presence = None if obs.blind or self.mode or not self.enabled.isChecked() else obs.face_present
        absent = self.face_absence.update(presence,now,self.absence_delay.value())
        tracking_lost = not obs.face_present or (not obs.blink and (not obs.usable or mapping['monitor'] is None))
        eligible = tracking_lost and not self.mode and self.enabled.isChecked()
        was_holding = self.face_loss_holding
        loss_started = self.locked_face_loss.started
        self.face_loss_holding = self.locked_face_loss.update(
            not eligible,now,self.dwell.active,self.face_loss_delay.value())
        if self.face_loss_holding:
            absent = False
            self.indicator_loss_seconds = self.face_loss_delay.value()
        elif not tracking_lost:
            self.indicator_loss_seconds = None
            if was_holding:
                # Recovery must not replay the pre-loss timeout or count lost time.
                if isinstance(self.dwell,Dwell):
                    self.dwell.blink_since = None
                    self.dwell.since += max(0.,now-loss_started)
                else:
                    self.dwell.last_time = now
                    self.dwell.last_candidate = None
        if self.locked_face_loss.expired:
            self.dwell = self.make_focus_controller()
        if now - self.last_diagnostic_save >= 2:
            self.last_diagnostic_save = now
            try:
                DATA.mkdir(parents=True,exist_ok=True)
                (DATA / 'live-diagnostics.json').write_text(json.dumps({
                    'time':time.strftime('%Y-%m-%d %H:%M:%S'),
                    'reason':self.tracking_reason, 'frame_size':list(obs.frame_size),
                    'face_count':obs.face_count, 'quality':float(obs.quality),
                    'usable':bool(obs.usable), 'blink':bool(obs.blink),
                    'engine':self.engine.currentData(), 'mode':self.mode,
                    'features':obs.features.tolist() if obs.features is not None else None,
                    'mapping':mapping,'absence_dimming':absent,'locked_face_loss_hold':self.face_loss_holding,
                    'locked_monitor':self.dwell.active,
                    'loss_hold_seconds':self.face_loss_delay.value(),
                    'loss_remaining_seconds':max(0.,self.face_loss_delay.value()-(now-self.locked_face_loss.started))
                        if self.face_loss_holding else 0.,
                    'overlay_opacities':[o.fader.current for o in self.overlays]
                }, ensure_ascii=False, indent=2), encoding='utf-8')
            except OSError:
                pass
        guess = mapping['monitor']
        blink = bool(obs.blink)
        if absent:
            self.dwell = self.make_focus_controller()
        active = (self.dwell.active if self.face_loss_holding else self.dwell.update(guess,now,blink=blink))
        self.indicator_tracking = bool(obs.usable and obs.face_present and not obs.blind and not self.face_loss_holding)
        if active is not None or guess is not None:
            self.indicator_monitor = active if active is not None else guess
        if self.mode:
            if self.waiting_for_retry:
                return
            elapsed = obs.timestamp - self.started
            if 1.0 <= elapsed < 10:
                m, p = self.tasks[self.task_index]
                if obs.usable:
                    self.point_count += 1
                    if self.mode == 'calibrate':
                        self.samples.append(obs.features.tolist())
                        self.targets.append(m.rect.denormalize(*p))
                else:
                    reason = '깜빡임' if obs.blink else self.tracking_reason.split(' | ')[0]
                    self.point_failures[reason] = self.point_failures.get(reason, 0) + 1
                if self.mode in ('validate', 'candidate_validate'):
                    self.rows.append({'expected':m.index, 'predicted':guess,
                                      'target':list(m.rect.denormalize(*p)),
                                      'features':obs.features.tolist() if obs.usable else None,
                                      'usable':bool(obs.usable), 'inference_ms':obs.inference_ms})
                self.target.detail = (f'유효 표본 {self.point_count}/12 | {self.tracking_reason}' +
                    f' | 입력 {obs.frame_size[0]}×{obs.frame_size[1]}' +
                    (' | 수집 시간 자동 연장 중' if elapsed >= 3.5 else ''))
                self.target.update()
            return
        self.apply_dimming(None if absent else active if self.enabled.isChecked() else None,now,
                           valid=guess is not None and guess==active and not blink,absent=absent)
        state = '판단 불가' if active is None else f'모니터 {active+1}'
        if absent:
            state = '자리 비움 · 전체 화면 디밍'
        if guess is None:
            state += f" · {mapping['reason']}"
        if guess is not None and active is None:
            state = f'모니터 {guess+1} 응시 {now-self.dwell.since:.1f} / {self.hold_time.value():.1f}초'
        if obs.usable and len(obs.features) == 12:
            state += (f' | 머리 좌우 {obs.features[0]:.0f}° / 상하 {obs.features[1]:.0f}°'
                      f' | 눈 상대 좌우 {np.mean(obs.features[[6,8]]):.0f}°'
                      f' / 상하 {np.mean(obs.features[[7,9]]):.0f}°')
        elif obs.usable and len(obs.features) == 6:
            state += f' | 융합 좌우 {obs.features[0]:.0f}° / 상하 {obs.features[1]:.0f}°'
        if self.dimmed_active is not None:
            target = max((o.fader.target for o in self.overlays),default=0.)
            state += f' | 디밍 집중 {self.focus_depth.elapsed:.1f}초 · 목표 어둡기 {target:.0%}'
        if self.worker is not None:
            self.update_focus_preview(guess,active,now,absent)
            if absent:
                message = '얼굴이 보이지 않아 모든 화면을 부드럽게 어둡게 합니다.'
            elif self.model is None:
                message = '화면 연결이 필요합니다. 재보정을 진행해 주세요.'
            elif isinstance(self.model,BoundaryModel) and active is not None and guess!=active:
                message = '경계에서 기존 집중을 유지합니다. 어둡기는 더 증가하지 않습니다.'
            elif guess is None:
                message = '시선을 옮겨도 괜찮아요. 화면을 밝게 유지합니다.'
            elif self.dimmed_active is not None:
                message = f'{self.dimmed_active+1}번 화면에 집중 중 · 나머지 화면을 부드럽게 어둡게 합니다.'
            else:
                message = f'{guess+1}번 화면을 바라보고 있어요.'
            if not self.face_loss_holding:
                self.dashboard.message.setText(message)
        self.status.setText(f'{state} | 얼굴 {obs.face_count} | 품질 {obs.quality:.2f} | '
                            f'추론 {obs.inference_ms:.1f} ms' +
                            f'\n{self.tracking_reason} | 입력 {obs.frame_size[0]}×{obs.frame_size[1]}' +
                            (' | 보정이 필요합니다' if self.model is None else ''))

    def complete(self):
        mode = self.mode
        self.mode = None
        self.waiting_for_retry = False
        self.target.hide()
        DATA.mkdir(parents=True,exist_ok=True)
        if mode == 'calibrate':
            self.pending = {'samples':self.samples, 'targets':self.targets,
                            'created':time.strftime('%Y-%m-%d %H:%M:%S')}
            if self.engine.currentData()==FUSION_VERSION:
                self.pending['boundary_schema'] = SCHEMA
            try:
                self.candidate_model = fit_sessions(self.profile['sessions'] + [self.pending], self.monitors)
            except Exception as exc:
                self.cancel()
                QMessageBox.warning(self, tr('학습 실패'), tr(str(exc)))
                return
            # A fresh temporal holdout is never used for fitting.
            self.begin('candidate_validate')
        elif mode == 'candidate_validate':
            self.finish_candidate()
        else:
            self.set_profile_locked(False)
            total = len(self.rows)
            metrics = evaluate(self.model,[self.rows],self.monitors)
            accuracy = metrics['accuracy']
            report = {**metrics,'frames':total,'layout':self.signature,'rows':self.rows}
            path = DATA / f'validation-{time.strftime("%Y%m%d-%H%M%S")}.json'
            path.write_text(json.dumps(report, indent=2), encoding='utf-8')
            self.status.setText(f'검증 정확도 {accuracy:.1%}\n결과 파일: {path}')
            self.sync_dashboard()
            detail = '\n'.join(f"{m.index+1}번 화면  {metrics['per_monitor'][str(m.index+1)]:.1%}"
                               for m in self.monitors)
            if isinstance(self.model,BoundaryModel):
                detail += f"\n내부 확정 비율: {metrics['decision_coverage']:.1%}\n경계에서는 새 화면으로 전환하지 않습니다."
            QMessageBox.information(self, tr('검증 완료'),tr(
                f'인식 정확도 {accuracy:.1%}\n\n{detail}\n\n'
                '이번 응시 검사 결과입니다. 평소 사용감과 함께 확인해 주세요.'))

    def finish_candidate(self):
        try:
            validation = self.profile['validation'] + [self.rows]
            baseline = evaluate(self.model, validation, self.monitors) if self.model else None
            candidate = evaluate(self.candidate_model, validation, self.monitors)
            upgrade = should_adopt_boundary(self.model,self.candidate_model,baseline,candidate)
            accepted = (should_promote(baseline, candidate) or upgrade)
            if isinstance(self.candidate_model,BoundaryModel):
                accepted = (accepted and candidate.get('decision_coverage',0)>=.70 and
                            min(candidate.get('per_monitor_decision_coverage',{'all':0}).values())>=.70)
            # No changes to the live profile/model until the atomic save succeeds.
            updated = dict(self.profile)
            updated['attempts'] += 1
            updated['last_result'] = {'accepted':accepted, 'baseline':baseline, 'candidate':candidate}
            if upgrade:
                updated['last_result']['policy'] = 'boundary-upgrade-noninferior'
            if accepted:
                updated['accepted_score'] = candidate
                if upgrade:
                    updated['previous_boundary_model'] = self.profile['model']
                updated.update(context=self.context(), model=self.candidate_model.to_dict(),
                    sessions=self.profile['sessions'] + [self.pending], validation=validation)
            self.store.save(self.profile_select.currentData(), updated)
            self.profile = updated
            if accepted:
                self.model = self.candidate_model
            previous = '없음' if baseline is None else f"{baseline['accuracy']:.1%}"
            detail = '\n'.join(f'{k}번: {v:.1%}' for k,v in candidate['per_monitor'].items())
            message = (f"{'새 보정 채택' if accepted else '새 보정 폐기 · 기존 모델 유지'}\n"
                       f"동일 검증에서 기존 {previous} → 후보 {candidate['accuracy']:.1%}\n{detail}\n" +
                       ('기존 정확도를 유지하여 9점 경계 모델로 전환했습니다.' if accepted and upgrade else
                        '더 나은 결과를 보이는 보정만 누적합니다.'))
            if isinstance(self.candidate_model,BoundaryModel):
                message += f"\n내부 확정 비율: {candidate['decision_coverage']:.1%}"
            self.cancel()
            self.refresh_profile_info()
            QMessageBox.information(self, tr('누적 보정 결과'), tr(message))
        except Exception as exc:
            self.cancel()
            QMessageBox.warning(self, tr('검증·저장 실패'), tr(f'기존 모델을 유지합니다.\n{exc}'))

    def score(self, index):
        rows = [r for r in self.rows if r['expected']==index]
        return {'frames':len(rows), 'accuracy':sum(r['predicted']==index for r in rows)/max(1,len(rows))}

    def cancel(self):
        self.reset_dimming()
        self.mode = None
        self.waiting_for_retry = False
        self.pending = None
        self.candidate_model = None
        self.set_profile_locked(False)
        self.target.hide()
        self.sync_dashboard()

    def closeEvent(self, event):
        if self.tray is not None and self.tray.isVisible() and not self.quitting:
            self.settings_window.close()
            self.hide()
            event.ignore()
            return
        self.cancel()
        self.pending_session = None
        self.reset_dimming(immediate=True)
        if self.worker and self.worker.isRunning():
            self.worker.requestInterruption()
            if not self.worker.wait(1500):
                self.status.setText('카메라 종료 중입니다. 잠시 후 창을 다시 닫으세요.')
                event.ignore()
                return
        self.timer.stop()
        self.animation_timer.stop()
        self.settings_window.close()
        self.target.close()
        self.indicator.close()
        for overlay in self.overlays:
            overlay.close()
        if self.tray:
            self.tray.hide()
        event.accept()
        if self.quitting:
            QApplication.instance().quit()


def main():
    detach_console()
    app = QApplication(sys.argv)
    app.setApplicationName('Monitor Focus')
    DATA.mkdir(parents=True,exist_ok=True)
    instance_lock = QLockFile(str(DATA / 'monitor-focus.lock'))
    instance_lock.setStaleLockTime(0)
    server_name = 'monitor-focus-'+hashlib.sha256((str(DATA.resolve())+str(Path.home())).encode()).hexdigest()[:20]
    if not instance_lock.tryLock(0):
        connection = QLocalSocket()
        connection.connectToServer(server_name)
        connection.waitForConnected(1000)
        connection.disconnectFromServer()
        return 0
    server = QLocalServer()
    QLocalServer.removeServer(server_name)
    server.listen(server_name)
    window = Window(enable_tray=True)
    def activate_existing():
        connection = server.nextPendingConnection()
        window.show_window()
        if connection:
            connection.disconnectFromServer()
            connection.deleteLater()
    server.newConnection.connect(activate_existing)
    window.show()
    # A hidden script host's initial show flag can also hide the first GUI
    # window. Show again after that startup flag has been consumed.
    def reveal_window():
        window.hide()
        window.show_window()
    QTimer.singleShot(0,reveal_window)
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
