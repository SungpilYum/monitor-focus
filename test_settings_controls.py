from PySide6.QtCore import Qt,QPointF,QPoint,QEvent
from PySide6.QtGui import QWheelEvent,QMouseEvent
from PySide6.QtWidgets import QApplication,QStyleOptionSpinBox,QStyle
from PySide6.QtTest import QTest
from app_ui import ClickOnlySpinBox,ClickOnlyDoubleSpinBox
import pytest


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
