import pytest
from i18n import set_language


@pytest.fixture(autouse=True)
def korean_test_locale(monkeypatch):
    monkeypatch.setenv('MONITOR_FOCUS_LANGUAGE','ko')
    set_language('ko')
    yield
    set_language('ko')
