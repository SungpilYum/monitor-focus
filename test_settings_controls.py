from PySide6.QtCore import Qt,QPointF,QPoint,QEvent
from PySide6.QtGui import QWheelEvent,QMouseEvent
from PySide6.QtWidgets import QApplication,QStyleOptionSpinBox,QStyle
from PySide6.QtTest import QTest
from app_ui import ClickOnlySpinBox,ClickOnlyDoubleSpinBox
from app_ui import SettingsScrollArea
import pytest


def test_settings_wheel_scrolls_page_over_focused_controls_and_open_combo(tmp_path,monkeypatch):
    import monitor_focus
    from PySide6.QtWidgets import QComboBox,QAbstractSpinBox,QCheckBox
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    app = QApplication.instance() or QApplication([])
    window = monitor_focus.Window()
    window.settings_window.show()
    app.processEvents()
    scroll = window.settings_window.findChild(SettingsScrollArea)
    bar = scroll.verticalScrollBar()
    assert bar.maximum()>200
    def wheel(target):
        bar.setValue(100)
        target.setFocus()
        event = QWheelEvent(QPointF(5,5),QPointF(target.mapToGlobal(QPoint(5,5))),QPoint(),QPoint(0,-120),
            Qt.MouseButton.NoButton,Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.NoScrollPhase,False)
        QApplication.sendEvent(target,event)
        assert bar.value()>100
    for combo in scroll.widget().findChildren(QComboBox):
        previous = combo.currentIndex()
        wheel(combo)
        assert combo.currentIndex()==previous
    bar.setValue(100)
    pixel_wheel = QWheelEvent(QPointF(5,5),QPointF(5,5),QPoint(0,-45),QPoint(),
        Qt.MouseButton.NoButton,Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.ScrollUpdate,False)
    previous = window.indicator_mode.currentIndex()
    QApplication.sendEvent(window.indicator_mode,pixel_wheel)
    assert bar.value()==145 and window.indicator_mode.currentIndex()==previous
    for spin in scroll.widget().findChildren(QAbstractSpinBox):
        previous = spin.value()
        wheel(spin.lineEdit())
        assert spin.value()==previous
    for check in scroll.widget().findChildren(QCheckBox):
        previous = check.isChecked()
        wheel(check)
        assert check.isChecked()==previous
    combo = window.indicator_mode
    previous = combo.currentIndex()
    combo.showPopup()
    app.processEvents()
    wheel(combo.view().viewport())
    assert combo.currentIndex()==previous and not combo.view().isVisible()
    scroll.ensureWidgetVisible(combo)
    app.processEvents()
    combo.showPopup()
    app.processEvents()
    QTest.qWait(180)  # Qt guards the first popup release against accidental clicks.
    index = combo.model().index((previous+1)%combo.count(),0)
    QTest.mouseClick(combo.view().viewport(),Qt.MouseButton.LeftButton,pos=combo.view().visualRect(index).center())
    assert combo.currentIndex()==index.row()
    window.close()


@pytest.mark.parametrize('kind',[ClickOnlySpinBox,ClickOnlyDoubleSpinBox])
def test_wheel_and_drag_do_not_change_value_but_typing_and_arrow_clicks_work(kind):
    app = QApplication.instance() or QApplication([])
    spin = kind()
    spin.setRange(0,100)
    spin.setValue(20)
    spin.resize(200,45)
    spin.show()
    app.processEvents()
    wheel = QWheelEvent(QPointF(50,20),QPointF(50,20),QPoint(),QPoint(0,120),
                        Qt.MouseButton.NoButton,Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase,False)
    QApplication.sendEvent(spin,wheel)
    assert spin.value()==20
    editor = spin.lineEdit()
    editor.deselect()
    editor.setCursorPosition(0)
    drag = QMouseEvent(QEvent.Type.MouseMove,QPointF(100,10),QPointF(100,10),
                       Qt.MouseButton.NoButton,Qt.MouseButton.LeftButton,Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(editor,drag)
    assert spin.value()==20 and not editor.hasSelectedText()
    editor.selectAll()
    QTest.keyClicks(editor,'35')
    QTest.keyClick(editor,Qt.Key.Key_Return)
    assert spin.value()==35
    option = QStyleOptionSpinBox()
    spin.initStyleOption(option)
    up = spin.style().subControlRect(QStyle.ComplexControl.CC_SpinBox,option,
        QStyle.SubControl.SC_SpinBoxUp,spin).center()
    QTest.mousePress(spin,Qt.MouseButton.LeftButton,pos=up)
    assert spin.value()==36
    QTest.qWait(550)
    assert spin.value()==36  # Holding the button must not repeat.
    QTest.mouseRelease(spin,Qt.MouseButton.LeftButton,pos=up)
    down = spin.style().subControlRect(QStyle.ComplexControl.CC_SpinBox,option,
        QStyle.SubControl.SC_SpinBoxDown,spin).center()
    QTest.mouseClick(spin,Qt.MouseButton.LeftButton,pos=down)
    assert spin.value()==35
    spin.close()
