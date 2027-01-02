"""在瀏覽器裡的 Python 跑核心的測試，把每一個測試的結果收成清單。

由 ``worker.js`` 呼叫；本機的 Python 也能跑，用來確認收集的方式沒有漏。
"""

from __future__ import annotations

import os
import time
from typing import Any

import pytest

GEOMETRY = ('test_mesh.py', 'test_flatten.py', 'test_last_charts.py')
"""門檻要求全部通過的三個檔。其他的測試也跑，只記錄。"""


class Collector:
    def __init__(self) -> None:
        self.tests: dict[str, dict[str, Any]] = {}

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        entry = self.tests.setdefault(report.nodeid, {'outcome': 'passed', 'seconds': 0.0})
        entry['seconds'] += report.duration
        if report.outcome != 'passed' and entry['outcome'] != 'failed':
            entry['outcome'] = report.outcome
            crash = getattr(report.longrepr, 'reprcrash', None)
            entry['reason'] = (crash.message if crash else str(report.longrepr)).strip()[:400]


def run(root: str) -> dict[str, Any]:
    os.chdir(root)
    collector = Collector()
    started = time.perf_counter()
    code = pytest.main(['-q', '-p', 'no:cacheprovider', 'python/tests'], plugins=[collector])
    groups: dict[str, dict[str, Any]] = {}
    for name, entry in collector.tests.items():
        file = name.split('::')[0].rsplit('/', 1)[-1]
        group = groups.setdefault(
            'geometry' if file in GEOMETRY else 'others', {'passed': 0, 'not_passed': []}
        )
        if entry['outcome'] == 'passed':
            group['passed'] += 1
        else:
            group['not_passed'].append({'test': name.removeprefix('python/tests/'), **entry})
    return {'exit_code': int(code), 'seconds': time.perf_counter() - started, **groups}
