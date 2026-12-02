"""Runtime Korean/English UI localization; stored profile data stays unchanged."""
import re
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton, QCheckBox, QComboBox, QDialog

_language = 'ko'

TEXT = {
    '카메라 영상 회전 (중단 후 변경)':'Camera image rotation (stop before changing)',
    '회전 없음':'No rotation',
    '오른쪽으로 90°':'90° clockwise',
    '왼쪽으로 90°':'90° counterclockwise',
    '실시간 얼굴 모니터링에서 얼굴이 똑바로 보이도록 선택하세요. 회전을 바꾸면 새 프로필에서 재보정해 주세요.':'Choose an upright face in live monitoring. After changing rotation, calibrate a new profile.',
    '추적 손실 시 안쪽 빛 파동':'Inward light waves when tracking is lost',
    '화면 가장자리와의 간격 (px · 0은 밀착)':'Distance from screen edge (px; 0 is flush)',
    '집중 상태 표시':'Show focus indicator',
    '집중 표시 형태':'Focus indicator shape',
    '화면 전체 테두리':'Full screen border',
    '상단만':'Top only',
    '하단만':'Bottom only',
    '집중 해제 직전 색상 선택':'Choose focus-loss warning color',
    '추적 유실 · 디밍 유지':'Tracking lost · dimming held',
    '자세를 조정해 주세요 · 기존 디밍을 유지하고 있습니다.':'Adjust your posture · existing dimming is being held.',
    '집중 중 얼굴 손실 유지·경고 시간 (초 · 0은 비활성)':'Hold locked focus and warn on face loss (seconds; 0 disables)',
    '화면 상단 상태 선 표시':'Show top-edge focus indicator',
    '상태 선 색상 선택':'Choose indicator color',
    '상태 선 최대 길이 (px)':'Maximum indicator length (px)',
    '상태 선 두께 (px)':'Indicator thickness (px)',
    '상태 선 불투명도 (%)':'Indicator opacity (%)',
    '추적 손실 시 상태 선 흔들림':'Shake indicator when tracking is lost',
    '경계에서는 새 화면으로 전환하지 않습니다.':'Boundary observations do not switch to another screen.',
    '내부 확정 비율: ':'Confident interior coverage: ',
    '새 경계 버퍼를 사용하려면 한 번 재보정해 주세요.':'Recalibrate once to enable the new boundary buffers.',
    '화면 전환 민감도 (9점 경계 보정 후 적용)':'Screen-switch sensitivity (requires 9-point calibration)',
    '낮음 · 집중을 오래 유지':'Low · hold focus longer', '보통':'Normal',
    '높음 · 좁은 경계 버퍼':'High · narrower boundary buffer',
    ' | 9점 경계 버퍼 활성':' | 9-point boundary buffers active',
    ' | 새 경계 버퍼는 9점 재보정이 필요합니다.':' | Recalibrate 9 points to enable boundary buffers.',
    '화면 경계 버퍼: 기존 집중 유지':'Screen-edge buffer: holding focus',
    '화면 내부: 확실한 모니터 판정':'Screen interior: confident match',
    '화면 사이 버퍼: 기존 집중 유지':'Between screens: holding focus',
    '방향 불확실: 기존 집중 유지':'Uncertain direction: holding focus',
    '경계에서 기존 집중을 유지합니다. 어둡기는 더 증가하지 않습니다.':'Holding focus at the boundary. Dimming is paused.',
    '기존 정확도를 유지하여 9점 경계 모델로 전환했습니다.':'Validation accuracy was preserved; 9-point boundary rules are now active.',
    '화면 경계를 구분할 수 없습니다. 모서리를 다시 보정해 주세요.':'Cannot separate the screen boundaries. Recalibrate the corners.',
    '9점 경계 보정이 필요합니다.':'9-point boundary calibration is required.',
    '보정 표적의 모니터를 찾을 수 없습니다.':'Cannot find the screen for a calibration target.',
    '경계 표적의 유효 표본이 부족합니다. 다시 보정해 주세요.':'Not enough usable samples at a boundary target. Please recalibrate.',
    '경계 보정 표본과 표적 수가 일치하지 않습니다.':'Boundary samples and targets do not match.',
    '자리 비움':'Away', '자리 비움 · 전체 화면 디밍':'Away · dimming all screens',
    '얼굴이 안 보일 때 전체 디밍까지 대기 시간 (초)':'Dim all screens after no face is detected (seconds)',
    '얼굴이 보이지 않아 모든 화면을 부드럽게 어둡게 합니다.':'No face detected. Gently dimming every screen.',
    '언어': 'Language', '언어 / Language':'Language', '설정': 'Settings', '설정 열기': 'Open settings',
    '기본 프로필':'Default profile', '얼굴 중심 Kalman 프로필':'Head-first Kalman profile',
    '작동 시작':'Start focus', '작동 중단':'Stop focus', '재보정':'Recalibrate',
    '정확도 검증':'Check accuracy', '대기 중':'Standby', '작동 중':'Focusing',
    '중단 중':'Stopping', '재보정 중':'Calibrating', '검증 중':'Checking accuracy',
    '준비 중':'Getting ready', '카메라 확인 필요':'Check camera',
    '바라보는 화면만\n선명하게.':'Your focus.\nOne screen at a time.',
    '시선이 머무는 동안, 나머지는 부드럽게 어두워집니다.':'Keep your screen clear. Let the others gently fade.',
    '작동 시작을 눌러 집중을 시작하세요.':'Start focus when you are ready.',
    '창을 닫아도 트레이에서 계속 실행됩니다.':'Close this window to keep running in the system tray.',
    '창을 닫으면 프로그램이 종료됩니다.':'Closing this window exits the app.',
    '추정 방식 (프로필마다 별도 보정)':'Tracking method (calibration is specific to each method)',
    '얼굴 중심 Kalman + 선택적 눈 측정':'Head-first Kalman fusion with optional eye tracking',
    '3D 얼굴·안구 기하 복원 (실험)':'3D head and eye geometry (experimental)',
    '기존 얼굴 자세 + 2D 홍채':'Legacy head pose and 2D iris tracking',
    '보정 프로필 (카메라 위치가 달라지면 새 프로필 사용)':'Calibration profile (use a new profile if the camera moves)',
    '새 프로필 만들기':'Create profile', '새 프로필':'New profile',
    '프로필 이름 (예: 집 책상)':'Profile name (e.g. Home desk)',
    '카메라 번호 (기본 0). 영상은 저장하지 않습니다.':'Camera index (default: 0). Video is never saved.',
    '한 화면을 연속해서 바라본 뒤 디밍할 시간 (초)':'Look at one screen before dimming (seconds)',
    '깜빡임·짧은 인식 공백 허용 시간 (초)':'Blink and tracking-gap tolerance (seconds)',
    '최대 어둡기 (검은 오버레이 %)':'Maximum dimming (black overlay %)',
    '최대 어둡기까지 집중할 시간 (디밍 시작 후 초)':'Time to maximum dimming (seconds after dimming starts)',
    '밝음→최대 어둡기 전환 시간 (초 · 복원은 2배 빠름)':'Full dimming transition (seconds; brightening is 2× faster)',
    '자동 디밍 사용 (다른 화면·판단 불가 시 전체 복원)':'Enable automatic dimming (restore when focus changes)',
    '전체 복원 및 자동 디밍 끄기':'Restore all screens and disable dimming',
    '카메라 시작 → 보정 → 별도 검증 순서로 진행하세요.':'Start the camera, calibrate, then check accuracy.',
    '실시간 3D 얼굴 방향 모니터링 켜기':'Show live 3D head-direction monitor',
    '열기':'Open', '종료':'Quit', 'Monitor Focus · 설정':'Monitor Focus · Settings',
    'Monitor Focus · 대기 중':'Monitor Focus · Standby',
    '먼저 재보정으로 화면을 연결해 주세요.':'Recalibrate first to connect your screens.',
    '재보정으로 화면을 먼저 연결해 주세요.':'Connect your screens with Recalibrate.',
    '화면 연결이 필요합니다. 재보정을 진행해 주세요.':'Your screens need calibration. Choose Recalibrate.',
    '카메라를 확인한 뒤 다시 시작해 주세요. 자세한 내용은 설정에서 볼 수 있습니다.':'Check your camera and try again. See Settings for details.',
    '화면에 표시되는 점을 자연스럽게 바라봐 주세요.':'Look naturally at the dots on each screen.',
    '시선을 확인하고 있습니다.':'Finding your focus.',
    '시선을 옮겨도 괜찮아요. 화면을 밝게 유지합니다.':'Take a look around. Your screens stay bright.',
    '모니터 배치가 바뀌었습니다. 다시 보정하세요.':'Your display layout changed. Please recalibrate.',
    '저장된 보정을 불러왔습니다. 카메라 위치·자세가 바뀌었다면 다시 보정하세요.':'Calibration loaded. Recalibrate if your camera or posture changed.',
    '카메라 초기화 중…':'Starting camera…', '카메라 중지 요청됨':'Stopping camera…',
    '먼저 카메라를 시작하세요.':'Start the camera first.',
    '먼저 보정을 완료하세요.':'Complete calibration first.',
    '이 프로필의 카메라·배치가 다릅니다. 새 프로필을 만드세요.':'This profile uses a different camera or display layout. Create a new profile.',
    '카메라를 열 수 없습니다. 장치 번호·권한·다른 앱 사용 여부를 확인하세요.':'Cannot open the camera. Check its index, permissions, and other camera apps.',
    '카메라 연결이 끊겼습니다. 중지 후 다시 시작하세요.':'Camera disconnected. Stop and start again.',
    '카메라 종료 중입니다. 잠시 후 창을 다시 닫으세요.':'Waiting for the camera to stop. Please try closing again shortly.',
    '점을 자연스럽게 바라보세요. Esc: 취소':'Look naturally at the dot. Esc: cancel',
    '유효 표본 수집 중…':'Collecting usable samples…',
    '판단 불가':'No confident match', '보정 필요':'Not calibrated', '보정됨':'Calibrated',
    '없음':'None', '학습 실패':'Training failed', '검증 완료':'Accuracy check complete',
    '누적 보정 결과':'Calibration result', '검증·저장 실패':'Validation or saving failed',
    '새 보정 채택':'New calibration accepted',
    '새 보정 폐기 · 기존 모델 유지':'New calibration discarded; previous model retained',
    '더 나은 결과를 보이는 보정만 누적합니다.':'Only calibrations with better validation results are kept.',
    '이번 응시 검사 결과입니다. 평소 사용감과 함께 확인해 주세요.':'These are results from this check. Consider everyday performance too.',
    '기존 모델을 유지합니다.':'The previous model is retained.',
    'LIVE · 카메라 기준 / 좌우 반전 없음':'LIVE · Camera coordinates / not mirrored',
    '3D 표준 얼굴 모델 · 추정 자세 (사선 시점)':'3D canonical face · estimated pose (oblique view)',
    '카메라 입력 대기':'Waiting for camera', '얼굴 추적 없음 / 카메라를 시작하세요.':'No face tracked / start the camera.',
    '초록: 얼굴 방향':'Green: head direction', '노랑: Kalman 융합 방향':'Yellow: Kalman-fused direction',
    '초기화 중':'Initializing', '얼굴 추적 없음':'No face tracked', '얼굴 미검출':'No face detected',
    '깜빡임':'Blink', '인식 정상':'Tracking OK',
    '눈·얼굴 특징 품질 부족':'Insufficient eye/face quality',
    '얼굴·눈 특징 품질 부족':'Insufficient face/eye quality',
    '얼굴 3D 정합점 부족':'Too few 3D face inliers', '얼굴 자세 복원 불안정':'Unstable head reconstruction',
    '얼굴 재투영 오차 초과':'Excessive face reprojection error',
    '얼굴 자세 정상':'Head pose OK', '3D 복원 정상':'3D reconstruction OK',
    '랜드마크 누락·비정상 값':'Missing or invalid landmarks', '좌우 눈 방향 불일치':'Left/right eye disagreement',
    'RANSAC 얼굴 복원':'RANSAC head reconstruction', '검증된 PnP 얼굴 복원':'Validated PnP head reconstruction',
    '방향 측정 없음':'No direction measurement', '채택된 보정 모델 없음':'No accepted calibration model',
    '방향 값 비정상':'Invalid direction', '보정된 모니터 없음':'No calibrated screen',
    '보정한 방향 범위 밖':'Outside calibrated direction range',
    '두 모니터 방향 경계: 판정 보류':'Between two screen directions: waiting for a clear match',
    '방향-모니터 연결 정상':'Direction matched to screen',
    '기존 좌표 모델: 보정 범위 밖':'Legacy model: outside calibrated range',
    '기존 좌표 모델: 화면 바깥 예측':'Legacy model: predicted point outside screens',
    '기존 좌표 모델: 화면 연결 정상':'Legacy model: screen matched',
    '기존 좌표 모델: 가장자리 보류':'Legacy model: near screen edge',
    '카메라 입력 부족':'Insufficient camera input',
    '검증에 모든 모니터가 포함되어야 합니다.':'Validation must include every screen.',
    '빈 보정 세션입니다.':'The calibration session is empty.',
    '서로 다른 추정 방식의 보정 표본은 섞을 수 없습니다.':'Calibration samples from different tracking methods cannot be combined.',
}

FRAGMENTS = {
    '채택 누적 ':'Accepted sessions: ', '회 / 완료 시도 ':' / completed attempts: ',
    ' | 모니터 연결 검증 ':' | Mapping check: ',
    ' | 기존 보정 모델 있음 (원본 학습 데이터 없음)':' | Legacy model available (no original samples)',
    ' | 현재 카메라·배치와 다름: 새 프로필을 만드세요':' | Different camera/layout: create a new profile',
    ' | 수집 시간 자동 연장 중':' | Extending capture time',
    ' | Space: 이 점 재시도 / Esc: 취소':' | Space: retry this point / Esc: cancel',
    '유효 표본 ':'Usable samples: ', '표본 부족 (':'Not enough samples (',
    '인식 정확도 ':'Recognition accuracy: ', '검증 정확도 ':'Validation accuracy: ',
    '결과 파일: ':'Result file: ', '동일 검증에서 기존 ':'On the same validation: previous ',
    ' → 후보 ':' → candidate ', ' | 얼굴 ':' | Faces: ', ' | 품질 ':' | Quality: ',
    ' | 추론 ':' | Inference: ', ' | 입력 ':' | Input: ',
    ' | 머리 좌우 ':' | Head yaw: ', '° | 눈 상대 좌우 ':'° | Relative eye yaw: ',
    '° / 상하 ':'° / pitch: ', ' | 융합 좌우 ':' | Fused yaw: ',
    ' | 디밍 집중 ':' | Sustained focus: ', '초 · 목표 어둡기 ':'s · target dimming: ',
    ' | 보정이 필요합니다':' | Calibration needed',
    ' | 눈 너비 ':' | Eye width: ', 'px (최소 8px)':'px (minimum: 8px)',
    ' | 얼굴 중심 + 눈 ':' | Head first + eyes: ', '개 보조':' used',
    ' | 깜빡임: 얼굴만 사용':' | Blink: using head only',
    '복원 연산 실패: ':'Reconstruction error: ', '융합 복원 실패: ':'Fusion error: ',
    '보라: 눈 측정 · 사용 ':'Purple: eye measurement · using ', '얼굴 yaw ':'Head yaw: ',
}


def set_language(language):
    global _language
    _language = language if language in ('ko','en') else 'ko'


def language():
    return _language


def tr(text):
    if _language == 'ko' or not text:
        return text
    if text in TEXT:
        return TEXT[text]
    result = text
    for source,target in sorted({**TEXT,**FRAGMENTS}.items(),key=lambda item:-len(item[0])):
        result = result.replace(source,target)
    result = re.sub(r'화면 (\d+)개',r'\1 screens',result)
    result = re.sub(r'(\d+)번 화면에 집중 중 · 나머지 화면을 부드럽게 어둡게 합니다\.',
                    r'Focused on screen \1 · gently dimming the others.',result)
    result = re.sub(r'(\d+)번 화면을 바라보고 있어요\.',r'Looking at screen \1.',result)
    result = re.sub(r'(\d+)번 화면의 9점 경계 보정을 완료해 주세요\.',r'Complete 9-point boundary calibration for screen \1.',result)
    result = re.sub(r'(\d+)번 화면의 흔들림이 경계 범위보다 큽니다\. 자세를 안정시키고 다시 보정해 주세요\.',
                    r'Screen \1 has too much tracking jitter. Steady your posture and recalibrate.',result)
    result = re.sub(r'(\d+)번 화면',r'Screen \1',result)
    result = re.sub(r'모니터 (\d+)',r'Screen \1',result)
    result = re.sub(r'(\d+)번: ',r'Screen \1: ',result)
    result = re.sub(r'(\d+)번 눈 영상 크기 부족',r'Eye \1 is too small in the image',result)
    result = re.sub(r'(\d+)번 눈 홍채 광선·안구 교점 없음',r'No iris ray/sphere intersection for eye \1',result)
    result = re.sub(r'(\d+)번 눈 상대 방향 복원 불안정',r'Unstable relative direction for eye \1',result)
    result = re.sub(r'(\d+)번 모니터 방향 표본 부족',r'Not enough direction samples for screen \1',result)
    result = result.replace(' 응시 ',' dwell ').replace('초','s').replace('회','').replace('개 · ',' · ')
    if result.startswith('Purple:'):
        result = result.replace('개',' eyes')
    return result


class _Text:
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self._source_text = self.text()
        super().setText(tr(self._source_text))

    def setText(self,text):
        self._source_text = text
        super().setText(tr(text))

    def retranslate(self):
        super().setText(tr(self._source_text))


class Label(_Text,QLabel): pass
class Button(_Text,QPushButton): pass
class CheckBox(_Text,QCheckBox): pass


class ComboBox(QComboBox):
    translate_items = True
    def addItem(self,text,userData=None):
        super().addItem(tr(text) if self.translate_items else text,userData)
        self.setItemData(self.count()-1,text,Qt.ItemDataRole.UserRole+20)

    def retranslate(self):
        if self.translate_items:
            for index in range(self.count()):
                self.setItemText(index,tr(self.itemData(index,Qt.ItemDataRole.UserRole+20)))


class Dialog(QDialog):
    def setWindowTitle(self,title):
        self._source_title = title
        super().setWindowTitle(tr(title))

    def retranslate(self):
        super().setWindowTitle(tr(self._source_title))


def retranslate(root):
    for widget in [root,*root.findChildren((QLabel))]:
        if hasattr(widget,'retranslate'):
            widget.retranslate()
    for kind in (QPushButton,QCheckBox,QComboBox,QDialog):
        for widget in root.findChildren(kind):
            if hasattr(widget,'retranslate'):
                widget.retranslate()
