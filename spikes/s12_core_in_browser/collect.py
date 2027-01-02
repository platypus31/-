"""技術驗證十二：從頭跑一遍，把結果整理成 ``results.json``。

    uv run python -m spikes.s12_core_in_browser.collect 工作資料夾

工作資料夾放在版本庫之外，裡面先解開 Pyodide 的完整套件包，一個版本一個子資料夾（取得方式見 README）：
``v029``（Python 3.13）與 ``v314``（Python 3.14）。步驟：打包核心與測試 → 下載 Pyodide 沒收的純 Python 套件
（網址與指紋取自 ``uv.lock``）→ 本機的 Python 跑 ``work.py``（鎖定檔的版本一次、和瀏覽器同版本的函式庫各一次）
→ 瀏覽器跑（``browser.ts``）→ 比對。

門檻寫在 README，量之前訂的。沒過的項目照實列出；跑得完就以 0 結束，因為這是一份量測，不是檢查。
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import tomllib
import urllib.request
import zipfile
from pathlib import Path
from statistics import median
from typing import Any

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

DISTRIBUTIONS = {'v029': '0.29.5', 'v314': '314.0.8'}
CORE_WHEELS = ('ezdxf',)
TEST_WHEELS = ('pytest', 'pluggy', 'iniconfig', 'packaging', 'pygments')
CORE_PATHS = ('python/shoemaker', 'schema', 'data/catalog')
"""網頁真的要帶的：核心的程式、格式定義、目錄。"""

MINIMUM = dict(
    entry.split('>=')
    for entry in tomllib.loads((ROOT / 'pyproject.toml').read_text('utf-8'))['project']['dependencies']
)
CHARTS = 'python/shoemaker/last/charts.py'
PATCHES = (
    # 瀏覽器裡的 Python 是 32 位元，陣列的索引型別是 int32；numpy 不肯把 int64 的個數悄悄轉過去。
    # 換成 np.intp（跟著平台走的索引型別）就好；在 64 位元的機器上它就是 int64，結果不變。
    ('segment = np.repeat(np.arange(len(pieces)), pieces)', 'pieces = pieces.astype(np.intp)\n    {line}'),
    ('owner = np.repeat(', 'covered = covered.astype(np.intp)\n        {line}'),
    ('first_pair = np.cumsum(offered) - offered', 'offered = offered.astype(np.intp)\n        {line}'),
)
"""讓核心在瀏覽器裡跑得動要改的地方。只改打包出去的那一份；正式的程式不在這項驗證裡動。"""

LIMITS = {
    'start_s': 10.0,
    'piece_s': 3.0,
    'half_s': 10.0,
    'slowdown': 5.0,
    'download_mb': 30.0,
    'difference_mm': 1e-6,
    'frame_ms': 100.0,
}


def sh(*command: str, **environment: str) -> str:
    print('>', ' '.join(command), file=sys.stderr)
    return subprocess.run(
        command, cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True, env={**os.environ, **environment}
    ).stdout


# ── 準備 ──────────────────────────────────────────────────────────────────────


def patched(source: str) -> str:
    for line, change in PATCHES:
        if source.count(line) != 1:
            raise SystemExit(f'{CHARTS} 變了，找不到要改的那一行：{line}')
        source = source.replace(line, change.format(line=line))
    return source


def pack(target: Path, *paths: str, patch: bool = False) -> int:
    listed = sh('git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z', '--', *paths)
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name in sorted(filter(None, listed.split('\0'))):
            content = (ROOT / name).read_bytes()
            if patch and name == CHARTS:
                content = patched(content.decode('utf-8')).encode('utf-8')
            archive.writestr(name, content)
    return target.stat().st_size


def fetch_wheels(folder: Path) -> None:
    """照鎖定檔的網址下載「不分平台」的套件檔，核對指紋。"""
    locked = {
        entry['name']: entry for entry in tomllib.loads((ROOT / 'uv.lock').read_text('utf-8'))['package']
    }
    (folder / 'wheels').mkdir(exist_ok=True)
    chosen: dict[str, list[str]] = {'core': [], 'tests': []}
    for group, names in (('core', CORE_WHEELS), ('tests', TEST_WHEELS)):
        for name in names:
            wheel = next(item for item in locked[name]['wheels'] if item['url'].endswith('-py3-none-any.whl'))
            target = folder / 'wheels' / wheel['url'].rsplit('/', 1)[1]
            if not target.exists():
                with urllib.request.urlopen(wheel['url']) as response:
                    target.write_bytes(response.read())
            if 'sha256:' + hashlib.sha256(target.read_bytes()).hexdigest() != wheel['hash']:
                raise SystemExit(f'{target.name} 的指紋和鎖定檔不同')
            chosen[group].append(f'wheels/{target.name}')
    (folder / 'wheels.json').write_text(json.dumps(chosen), encoding='utf-8')


def below_minimum(versions: dict[str, str]) -> list[str]:
    """哪幾個比 ``pyproject.toml`` 要求的舊。"""

    def key(text: str) -> list[int]:
        return [int(part) for part in text.split('.')[:2]]

    return [
        f'{name} {versions[name]}（要 {least} 以上）'
        for name, least in MINIMUM.items()
        if key(versions[name]) < key(least)
    ]


# ── 比對 ──────────────────────────────────────────────────────────────────────


def unpack(packed: dict[str, Any]) -> np.ndarray:
    return np.frombuffer(base64.b64decode(packed['base64']), dtype='<f8').reshape(packed['shape'])


def gap(a: dict[str, Any], b: dict[str, Any]) -> float:
    return float(np.abs(unpack(a) - unpack(b)).max())


def compare(browser: dict[str, Any], native: dict[str, Any]) -> dict[str, Any]:
    """同一份工作在兩邊的差。攤平另外列出是哪一個案例差最多。"""
    flat = {
        name: gap(case['positions'], native['flatten'][name]['positions'])
        for name, case in browser['flatten'].items()
    }
    worst = max(flat, key=lambda name: flat[name])
    pairs = [(case, native['flatten'][name]) for name, case in browser['flatten'].items()]
    return {
        'flatten_max_mm': flat[worst],
        'flatten_worst_case': worst,
        'iterations_equal': all(a['iterations'] == b['iterations'] for a, b in pairs),
        'edge_ratio_max': max(gap(a['edge_ratio'], b['edge_ratio']) for a, b in pairs),
        'lookup_max_mm': max(
            gap(case['positions'], native['lookup'][name]['positions'])
            for name, case in browser['lookup'].items()
        ),
        'polygon_area_mm2': abs(browser['polygon']['area_mm2'] - native['polygon']['area_mm2']),
        'dxf_outline_mm': gap(browser['dxf']['outline'], native['dxf']['outline']),
    }


def times(work: dict[str, Any]) -> dict[str, float]:
    """每一種工作的代表時間（秒）：同一個案例取中位數，再取最慢的案例。"""
    cases = work['flatten']

    def slowest(kind: str) -> float:
        return max(median(case['seconds']) for name, case in cases.items() if name.endswith(kind))

    return {
        'load_last': max(median(seconds) for seconds in work['load'].values()),
        'flatten_piece': slowest('一片'),
        'flatten_half': slowest('半面'),
        'lookup_10000_points': max(median(case['seconds']) for case in work['lookup'].values()),
        'polygon': median(work['polygon']['seconds']),
        'dxf_write_and_read': median(work['dxf']['seconds']),
    }


def slowdown(browser: dict[str, Any], native: dict[str, Any], kind: str) -> float:
    return max(
        median(case['seconds']) / median(native['flatten'][name]['seconds'])
        for name, case in browser['flatten'].items()
        if name.endswith(kind)
    )


def spread(runs: list[dict[str, float]]) -> dict[str, dict[str, float]]:
    return {
        key: {'median': median(run[key] for run in runs), 'max': max(run[key] for run in runs)}
        for key in runs[0]
    }


def slim(value: Any) -> Any:
    """寫進版本庫之前：拿掉座標，數字留四位有效數字。"""
    if isinstance(value, dict):
        return {
            key: slim(item)
            for key, item in value.items()
            if key not in ('positions', 'outline', 'edge_ratio')
        }
    if isinstance(value, list):
        return [slim(item) for item in value]
    return float(f'{value:.4g}') if isinstance(value, float) else value


def examine(name: str, folder: Path, locked: dict[str, Any], core_bytes: int) -> dict[str, Any]:
    sh('npx', 'tsx', 'spikes/s12_core_in_browser/browser.ts', str(folder), name)
    seen = json.loads((folder / f'browser-{name}.json').read_text('utf-8'))
    work = seen['work'].pop('result')
    tests = seen['tests'].pop('result')
    untouched = seen['tests_as_is'].pop('result')

    # 同版本的函式庫在本機再跑一次：分得出差異與快慢來自「換了版本」還是「換成瀏覽器」
    versions = work['versions']
    output = folder / f'native-{name}.json'
    pins = [f'{library}=={versions[library]}' for library in ('numpy', 'scipy', 'shapely', 'jsonschema')]
    python = '.'.join(versions['python'].split('.')[:2])
    command = ['uv', 'run', '--isolated', '--no-project', '--python', python]
    for pin in (*pins, f'ezdxf=={versions["ezdxf"]}'):
        command += ['--with', pin]
    sh(*command, 'python', '-m', 'spikes.s12_core_in_browser.work', str(output), PYTHONPATH='python')
    same = json.loads(output.read_text('utf-8'))

    required = [item for item in seen['sizes'] if item['file'] != 'project.zip']
    download = {
        kind: (sum(item[kind] for item in required) + core_bytes) / 1e6
        for kind in ('bytes', 'gzip', 'brotli')
    }
    first, again = spread(seen['first']), spread(seen['again'])
    speed, against = times(work), compare(work, locked)
    half, piece = slowdown(work, locked, '半面'), slowdown(work, locked, '一片')
    frame = max(run['longest_frame_ms'] for run in (*seen['first'], *seen['again'], seen['work']))

    def unexpected(run: dict[str, Any]) -> list[str]:
        """沒過、而且原因不是「要另外開一個程序」的測試。"""
        return [
            item['test']
            for item in run['geometry']['not_passed']
            if 'does not support processes' not in item['reason']
        ]

    return {
        'versions': versions,
        'chromium': seen['chromium'],
        'below_pyproject': below_minimum(versions),
        'passed': {
            'dependencies_load': set(versions) >= set(MINIMUM)
            and work['dxf']['read_back_max_difference_mm'] == 0,
            'dependency_versions': not below_minimum(versions),
            'geometry_tests_as_is': not unexpected(untouched),
            'geometry_tests_patched': not unexpected(tests),
            'cold_start': first['total_ms']['max'] / 1000 <= LIMITS['start_s'],
            'flatten_time': speed['flatten_piece'] <= LIMITS['piece_s']
            and speed['flatten_half'] <= LIMITS['half_s'],
            'flatten_slowdown': max(half, piece) <= LIMITS['slowdown'],
            'download': download['brotli'] <= LIMITS['download_mb'],
            'difference': against['flatten_max_mm'] <= LIMITS['difference_mm']
            and against['iterations_equal'],
            'page_stays_responsive': frame <= LIMITS['frame_ms'],
        },
        'start_first_ms': first,
        'start_again_ms': again,
        'seconds': {
            'browser': speed,
            'native_locked_versions': times(locked),
            'native_same_versions': times(same),
        },
        'flatten_slowdown': {
            'half': half,
            'piece': piece,
            'half_same_versions': slowdown(work, same, '半面'),
            'piece_same_versions': slowdown(work, same, '一片'),
        },
        'difference': {
            'to_native_locked_versions': against,
            'to_native_same_versions': compare(work, same),
            'native_same_to_native_locked': compare(same, locked),
        },
        'longest_frame_ms': frame,
        'heap_mb': {key: seen[key]['heap_bytes'] / 1e6 for key in ('work', 'tests')}
        | {'start': first['heap_bytes']['max'] / 1e6},
        'download_mb': download,
        'download_files': required,
        'core_zip_bytes': core_bytes,
        'tests_as_is': {
            'geometry_passed': untouched['geometry']['passed'],
            'geometry_unexpected': unexpected(untouched),
            'reasons': sorted({item['reason'] for item in untouched['geometry']['not_passed']}),
            'others_passed': untouched['others']['passed'],
        },
        'tests_patched': tests,
        'downloaded_again_on_second_visit': seen['downloaded_again'],
        'page_errors': seen['errors'],
        'work': work,
    }


def main(folder: Path) -> None:
    folder = folder.resolve()
    paths = (
        *(*CORE_PATHS, 'python/tests', 'data', 'fixtures', 'docs', 'pyproject.toml', 'spikes/__init__.py'),
        *('spikes/s2_last_charts', 'spikes/s12_core_in_browser/*.py'),
    )
    pack(folder / 'project-as-is.zip', *paths)
    pack(folder / 'project.zip', *paths, patch=True)
    core_bytes = pack(folder / 'core.zip', *CORE_PATHS)
    fetch_wheels(folder)
    native = folder / 'native.json'
    sh('uv', 'run', 'python', '-m', 'spikes.s12_core_in_browser.work', str(native))
    locked = json.loads(native.read_text('utf-8'))
    results = {
        'limits': LIMITS,
        'native': {'cpus': os.cpu_count(), 'work': locked},
        'pyodide': {
            release: examine(name, folder, locked, core_bytes)
            for name, release in DISTRIBUTIONS.items()
            if (folder / name).is_dir()
        },
    }
    (HERE / 'results.json').write_text(
        json.dumps(slim(results), ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    for release, result in results['pyodide'].items():
        print(release, json.dumps(result['passed'], ensure_ascii=False))


if __name__ == '__main__':
    main(Path(sys.argv[1]))
