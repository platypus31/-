"""在瀏覽器的 Python（Pyodide）裡跑核心的測試。由 ``tools/core-in-browser.mjs tests`` 在 Pyodide 裡載入。

跑的是 ``python/tests/`` 的全部，只有 ``NEEDS_PROCESS`` 列的不跑：它們要另外開一個程序，瀏覽器裡沒有程序可開。
那幾個在本機的 ``pytest`` 照跑。這張表只放「瀏覽器裡不可能跑」的，不是拿來放「跑不過」的。
"""

import os
import sys

import pytest

NEEDS_PROCESS = {
    'test_flatten.py::test_same_input_gives_the_same_bytes_in_another_process': '換一個程序再算一次',
    'test_last_charts.py::test_lookups_give_the_same_bytes_in_another_process': '換一個程序再算一次',
    'test_pack_build.py::test_same_input_gives_the_same_bytes_in_another_process': '換一個程序再算一次',
    'test_pack_build.py::test_font_is_not_read_until_a_pdf_is_written': '要在還沒載入核心的新程序裡，看它開了哪些檔',
    'test_pack_patterns.py::test_dxf_is_the_same_bytes_in_another_process': '換一個程序再算一次',
    'test_import_contract.py::': '執行 lint-imports 這支工具，檢查的是原始碼，和執行環境無關',
}
"""檔名與測試名稱的開頭 → 為什麼要另開程序。"""


class Suite:
    """拿掉不能跑的測試，並把失敗的原因收起來。"""

    def __init__(self) -> None:
        self.skipped: list[str] = []
        self.stale: list[str] = []
        self.failures: list[str] = []

    def pytest_collection_modifyitems(self, config: pytest.Config, items: list[pytest.Item]) -> None:
        names = {item.nodeid.rsplit('/', 1)[-1]: item for item in items}
        if not config.args[0].endswith('.py'):  # 只跑一個檔的時候，其他檔的名稱當然找不到
            self.stale = [
                start for start in NEEDS_PROCESS if not any(name.startswith(start) for name in names)
            ]
        self.skipped = [name for name in names if name.startswith(tuple(NEEDS_PROCESS))]
        items[:] = [item for name, item in names.items() if name not in self.skipped]

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.failed:
            self.failures.append(f'{report.nodeid}\n{report.longreprtext}')


def run(root: str, *paths: str) -> Suite:
    """在 ``root``（專案的複本）跑測試。``failures`` 是空的就是全過。"""
    os.chdir(root)
    # 程式可能剛被改過（確認檢查真的會紅的時候）：專案自己的模組全部重新載入，測試檔也算，它們拿著舊的那一份
    for name, module in list(sys.modules.items()):
        file = getattr(module, '__file__', None) or ''
        if name.split('.')[0] == 'shoemaker' or file.startswith(f'{root}/python/'):
            del sys.modules[name]
    import shoemaker

    if not (shoemaker.__file__ or '').startswith(f'{root}/python/'):
        raise RuntimeError(f'測到的不是 {root} 裡的核心，是 {shoemaker.__file__}')
    suite = Suite()
    code = pytest.main(['-q', '-p', 'no:cacheprovider', *(paths or ('python/tests',))], plugins=[suite])
    if code not in (pytest.ExitCode.OK, pytest.ExitCode.TESTS_FAILED):
        suite.failures.append(f'pytest 沒有正常跑完（代碼 {int(code)}）')
    return suite
