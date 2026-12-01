import json
import re
from PySide6.QtWidgets import QApplication,QLabel,QPushButton,QCheckBox
from i18n import tr,set_language


def test_runtime_switch_translates_dashboard_settings_and_returns_to_korean(tmp_path,monkeypatch):
    import monitor_focus
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    w.language_select.setCurrentIndex(w.language_select.findData('en'))
    assert w.dashboard.start.text() == 'Start focus'
    assert w.dashboard.calibrate.text() == 'Recalibrate'
    assert w.dashboard.validate.text() == 'Check accuracy'
    assert w.settings_window.windowTitle() == 'Monitor Focus · Settings'
    for root in (w.dashboard,w.settings_window):
        for kind in (QLabel,QPushButton,QCheckBox):
            for widget in root.findChildren(kind):
                assert not re.search('[가-힣]',widget.text()),widget.text()
    w.language_select.setCurrentIndex(w.language_select.findData('ko'))
    assert w.dashboard.start.text() == '작동 시작'
    assert w.settings_window.windowTitle() == 'Monitor Focus · 설정'
    w.close()


def test_language_persists_without_modifying_calibration_data(tmp_path,monkeypatch):
    import monitor_focus
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    key = w.profile_select.currentData()
    before = w.store.load(key)
    w.language_select.setCurrentIndex(w.language_select.findData('en'))
    assert w.store.load(key) == before
    assert json.loads((tmp_path/'settings.json').read_text())['language'] == 'en'
    w.close()
    monkeypatch.delenv('MONITOR_FOCUS_LANGUAGE')
    other = monitor_focus.Window()
    assert other.dashboard.start.text() == 'Start focus'
    other.close()


def test_dynamic_messages_and_diagnostics_are_translated():
    set_language('en')
    for text in ('모니터 2 응시 1.0 / 3.0초',
                 '유효 표본 5/12 | 2번 눈 영상 크기 부족 | 입력 1280×720',
                 '2번 화면에 집중 중 · 나머지 화면을 부드럽게 어둡게 합니다.',
                 '채택 누적 1회 / 완료 시도 2회 | 모니터 연결 검증 100.0%',
                 'RANSAC 얼굴 복원 | 얼굴 중심 + 눈 2개 보조',
                 '보라: 눈 측정 · 사용 1개',
                 '재보정: 모니터 1 / 1 / 15',
                 '2번 화면의 흔들림이 경계 범위보다 큽니다. 자세를 안정시키고 다시 보정해 주세요.',
                 '2번 화면의 9점 경계 보정을 완료해 주세요.'):
        assert not re.search('[가-힣]',tr(text)),tr(text)
