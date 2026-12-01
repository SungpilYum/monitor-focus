import numpy as np
from profiles import ProfileStore, fit_sessions, evaluate, should_promote
from eye_tracker.types import Monitor, Rect


def score(a, b):
    return {'accuracy': (a+b)/2, 'per_monitor': {'1': a, '2': b}}


def test_accept_only_improvement_without_large_monitor_regression():
    old = score(.8, .8)
    assert should_promote(old, score(.85, .85))
    assert not should_promote(old, old)
    assert not should_promote(old, score(.7, 1.0))
    assert not should_promote(None, score(.99, .65))
    assert should_promote(None, score(.9, .9))


def test_store_isolated_profiles_and_atomic_replace(tmp_path):
    store = ProfileStore(tmp_path)
    a, b = store.create('집'), store.create('회사')
    p = store.load(a)
    p['sessions'].append({'samples': [[1]], 'targets': [[2, 3]]})
    store.save(a, p)
    assert len(store.load(a)['sessions']) == 1
    assert store.load(b)['sessions'] == []
    assert len(store.list()) == 2
    assert not list(tmp_path.glob('*.tmp'))


def test_cumulative_training_and_temporal_validation():
    monitors = [Monitor(0,'A',Rect(0,0,1000,1000)), Monitor(1,'B',Rect(1000,0,1000,1000))]
    rng = np.random.default_rng(1)
    sessions = []
    for _ in range(2):
        x, y = [], []
        for index in range(2):
            for _ in range(30):
                row = rng.normal(0, .02, 8)
                row[0] += index * 2 - 1
                x.append(row.tolist())
                y.append([500 + index*1000, 500])
        sessions.append({'samples':x, 'targets':y})
    model = fit_sessions(sessions, monitors)
    rows = []
    for i in range(2):
        for _ in range(20):
            row = rng.normal(0,.02,8)
            row[0] += i*2-1
            rows.append({'expected': i, 'features':row.tolist()})
    result = evaluate(model,[rows],monitors)
    assert result['accuracy'] >= .95
    rows.append({'expected':0, 'features':None})
    assert evaluate(model,[rows],monitors)['accuracy'] < result['accuracy']


def test_rejected_candidate_keeps_model_and_drops_pending(tmp_path, monkeypatch):
    import monitor_focus
    from PySide6.QtWidgets import QApplication, QMessageBox
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    monkeypatch.setattr(QMessageBox,'information',lambda *args: None)
    monkeypatch.setattr(QMessageBox,'warning',lambda *args: (_ for _ in ()).throw(AssertionError(args[-1])))
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    original = object()
    w.model = original
    w.pending = {'samples':[[1]],'targets':[[2,3]]}
    w.candidate_model = object()
    w.rows = []
    monkeypatch.setattr(monitor_focus,'evaluate',lambda *args: score(.9,.9))
    w.finish_candidate()
    assert w.model is original
    assert w.pending is None and w.candidate_model is None
    assert w.store.load(w.profile_select.currentData())['sessions'] == []
    assert w.profile['attempts'] == 1
    w.close()


def test_accepted_candidate_accumulates_and_reloads(tmp_path, monkeypatch):
    import monitor_focus
    from PySide6.QtWidgets import QApplication, QMessageBox
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    monkeypatch.setattr(QMessageBox,'information',lambda *args: None)
    monkeypatch.setattr(QMessageBox,'warning',lambda *args: (_ for _ in ()).throw(AssertionError(args[-1])))
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    class FakeModel:
        def to_dict(self):
            return {'test':True}
    candidate = FakeModel()
    w.pending = {'samples':[[1]], 'targets':[[2,3]]}
    w.candidate_model = candidate
    w.rows = [{'expected':0,'features':[1]}]
    monkeypatch.setattr(monitor_focus,'evaluate',lambda *args: score(.95,.95))
    w.finish_candidate()
    saved = w.store.load(w.profile_select.currentData())
    assert len(saved['sessions']) == len(saved['validation']) == 1
    assert saved['context'] == w.context()
    assert saved['model'] == {'test':True}
    assert w.model is candidate
    assert w.pending is None
    w.close()


def test_training_automatically_enters_validation_and_cancel_discards(tmp_path, monkeypatch):
    import monitor_focus
    from PySide6.QtWidgets import QApplication
    monkeypatch.setattr(monitor_focus,'DATA',tmp_path)
    app = QApplication.instance() or QApplication([])
    w = monitor_focus.Window()
    class FakeWorker:
        def isRunning(self): return True
        def requestInterruption(self): pass
        def wait(self, timeout): return True
    w.worker = FakeWorker()
    candidate = object()
    monkeypatch.setattr(monitor_focus, 'fit_sessions', lambda *args: candidate)
    w.mode = 'calibrate'
    w.samples = [[0]*8]*12
    w.targets = [[200,200]]*12
    w.complete()
    assert w.mode == 'candidate_validate'
    assert w.pending['samples'] == [[0]*8]*12
    assert w.candidate_model is candidate
    assert not w.profile_select.isEnabled()
    w.cancel()
    assert w.pending is None and w.candidate_model is None
    assert not w.profile_select.isEnabled()  # Camera still running: engine must not switch.
    assert w.profile['sessions'] == []
    w.worker = None
    w.close()
