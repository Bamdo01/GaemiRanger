"""운용 본부 자동 회의는 꺼져 있다 (2026-12-16): 하네스 반복이 hq_tick 을 부르지 않는다"""

import inspect

from app import harness


def test_run_forever_does_not_call_hq_tick():
    src = inspect.getsource(harness)
    assert "evolve.hq_tick(" not in src
