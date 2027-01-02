#!/usr/bin/env python3
"""網頁要帶的第三方檔案，版本與指紋寫死在 ``apps/making/runtime.json``。這支工具產生它、也檢查它。

    uv run python tools/pin_runtime.py            重新產生（換版本、或核心多依賴一個套件時）
    uv run python tools/pin_runtime.py --check    只檢查清單和 pyproject.toml、uv.lock 對不對得上（不連網路）

清單裡有三種東西：瀏覽器裡的 Python（Pyodide）、核心依賴的 Python 套件、3D 檢視的函式庫；另外記了在 Pyodide 裡
跑核心的測試要用的套件，那幾個不會放進網站。下載與核對指紋是 ``tools/runtime.mjs`` 的事：託管服務打包時只有
Node，所以那一支不能是 Python。

**要帶哪些 Python 套件不是手寫的**：從 ``pyproject.toml`` 的 ``dependencies`` 出發，沿著 ``uv.lock`` 找出全部會
用到的套件。核心多依賴一個套件而忘了重新產生清單，``--check`` 就會列出少了哪一個。

重新產生時要下載 Pyodide 的完整套件包（約 340 MB，讀完就刪），因為清單同時記著「單檔的網址」與「完整套件包裡的
位置」兩種取得方式：兩邊是同一個檔、同一個指紋，其中一邊連不到就走另一邊。
"""

import argparse
import hashlib
import io
import json
import sys
import tarfile
import tempfile
import tomllib
import urllib.request
from pathlib import Path
from typing import Any

from packaging.markers import Marker
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'apps' / 'making' / 'runtime.json'

PYODIDE = '314.0.8'
THREE = '0.188.0'
TEST_PACKAGE = 'pytest'

ARCHIVES = {
    'pyodide-full': f'https://github.com/pyodide/pyodide/releases/download/{PYODIDE}/pyodide-{PYODIDE}.tar.bz2',
    'pyodide-npm': f'https://registry.npmjs.org/pyodide/-/pyodide-{PYODIDE}.tgz',
    'three-npm': f'https://registry.npmjs.org/three/-/three-{THREE}.tgz',
}
PYODIDE_FOLDER, THREE_FOLDER = f'pyodide-{PYODIDE}', f'three-{THREE}'
"""資料夾的名稱帶版本：換版之後網址跟著變，瀏覽器可以放心把舊網址的檔一直留著。"""
SINGLE = f'https://cdn.jsdelivr.net/pyodide/v{PYODIDE}/full/'
RUNTIME_FILES = (
    'pyodide.mjs',
    'pyodide.asm.mjs',
    'pyodide.asm.wasm',
    'pyodide-lock.json',
    'python_stdlib.zip',
)
VIEWER_FILES = (
    'LICENSE',
    'build/three.core.js',
    'build/three.module.js',
    'examples/jsm/controls/OrbitControls.js',
    'examples/jsm/loaders/GLTFLoader.js',
    'examples/jsm/utils/BufferGeometryUtils.js',
    'examples/jsm/utils/SkeletonUtils.js',
)
GITHUB = 'https://raw.githubusercontent.com/'
NOTICES = (
    ('pyodide', PYODIDE, f'pyodide/pyodide/{PYODIDE}/LICENSE'),
    ('cpython', '3.14.2', 'python/cpython/v3.14.2/LICENSE'),
    ('geos', '3.12.1', 'libgeos/geos/3.12.1/COPYING'),
    ('openblas', '0.3.31', 'OpenMathLib/OpenBLAS/v0.3.31/LICENSE'),
)
"""授權要求附上全文、但上面那些檔裡沒有附的：Pyodide 與它編譯進去的 Python，shapely 帶的 GEOS，scipy 帶的 OpenBLAS。
版本要和檔案裡的一致；換 Pyodide 的版本時一起核對。其他套件的授權全文在各自的檔案裡。"""
ENVIRONMENT = {
    'sys_platform': 'emscripten',
    'platform_system': 'Emscripten',
    'os_name': 'posix',
    'platform_machine': 'wasm32',
    'implementation_name': 'cpython',
    'platform_python_implementation': 'CPython',
    'python_version': '3.14',
    'python_full_version': '3.14.2',
}
"""瀏覽器裡的 Python 是什麼環境。套件的依賴有些只在某個作業系統上才要。"""

type Lock = dict[str, dict[str, Any]]


# ── 從 pyproject.toml 推出要帶哪些 ────────────────────────────────────────────


def requirements(project: str) -> dict[str, Requirement]:
    """核心直接依賴的套件與版本下限。"""
    listed = tomllib.loads(project)['project']['dependencies']
    return {canonicalize_name(each.name): each for each in map(Requirement, listed)}


def read_lock(text: str) -> Lock:
    return {entry['name']: entry for entry in tomllib.loads(text)['package']}


def closure(names: list[str], lock: Lock) -> set[str]:
    """這幾個套件，加上它們在瀏覽器的環境裡會用到的全部套件。"""
    found: set[str] = set()
    waiting = list(names)
    while waiting:
        name = waiting.pop()
        if name in found:
            continue
        if name not in lock:
            raise SystemExit(f'uv.lock 裡沒有 {name}，請先執行 uv lock')
        found.add(name)
        for needed in lock[name].get('dependencies', []):
            if 'marker' not in needed or Marker(needed['marker']).evaluate(ENVIRONMENT):
                waiting.append(needed['name'])
    return found


def problems(manifest: dict[str, Any], project: str, lock_text: str) -> list[str]:
    """清單和核心的依賴對不對得上。空的就是沒有問題。"""
    wanted, lock = requirements(project), read_lock(lock_text)
    needed = closure(list(wanted), lock)
    packages = {entry['name']: entry for entry in manifest['files'] if entry['group'] == 'package'}
    found = [
        f'核心依賴 {name}，但網頁要帶的清單裡沒有它；它在瀏覽器裡會載入失敗'
        for name in sorted(needed - set(packages))
    ]
    found += [
        f'清單裡有 {name}，但核心沒有用到它；使用者會白白多下載一個檔'
        for name in sorted(set(packages) - needed)
    ]
    for name, requirement in sorted(wanted.items()):
        if name in packages and not requirement.specifier.contains(packages[name]['version']):
            found.append(f'清單裡的 {name} 是 {packages[name]["version"]}，核心要求 {requirement.specifier}')
    paths = [entry['path'] for entry in manifest['files']]
    found += [f'清單裡有兩筆 {path}' for path in sorted({path for path in paths if paths.count(path) > 1})]
    return found


# ── 產生 ──────────────────────────────────────────────────────────────────────


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def download(url: str) -> bytes:
    if not url.startswith('https://'):
        raise SystemExit(f'只從 https 下載：{url}')
    print(f'下載 {url}', file=sys.stderr)
    with urllib.request.urlopen(url) as response:
        data: bytes = response.read()
    return data


def members(data: bytes, wanted: set[str]) -> dict[str, bytes]:
    """從套件包裡取出指定的檔。壓縮過的包只能從頭讀到尾，所以一次取完。"""
    found = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode='r|*') as archive:
        for member in archive:
            if member.name in wanted:
                stream = archive.extractfile(member)
                assert stream is not None
                found[member.name] = stream.read()
    missing = wanted - set(found)
    if missing:
        raise SystemExit(f'套件包裡沒有：{"、".join(sorted(missing))}')
    return found


def entry(path: str, group: str, name: str, version: str, data: bytes, **source: str) -> dict[str, str | int]:
    return {
        'path': path,
        'group': group,
        'name': name,
        'version': version,
        'bytes': len(data),
        'sha256': digest(data),
        **source,
    }


def build(project: str, lock_text: str) -> dict[str, Any]:
    lock = read_lock(lock_text)
    core = closure(list(requirements(project)), lock)
    tests = closure([TEST_PACKAGE], lock) - core
    archives = {name: download(url) for name, url in ARCHIVES.items()}

    files = []
    runtime = members(archives['pyodide-npm'], {f'package/{name}' for name in RUNTIME_FILES})
    for name in RUNTIME_FILES:
        data = runtime[f'package/{name}']
        files.append(
            entry(
                f'{PYODIDE_FOLDER}/{name}',
                'runtime',
                'pyodide',
                PYODIDE,
                data,
                archive='pyodide-npm',
                member=f'package/{name}',
            )
        )
    carried = json.loads(runtime['package/pyodide-lock.json'])['packages']
    wheels = {name: carried[name] for name in sorted(core | tests) if name in carried}
    unpacked = members(
        archives['pyodide-full'], {f'pyodide/{wheel["file_name"]}' for wheel in wheels.values()}
    )
    for name in sorted(core | tests):
        group = 'package' if name in core else 'test'
        if name in wheels:
            file, member = wheels[name]['file_name'], f'pyodide/{wheels[name]["file_name"]}'
            data = unpacked[member]
            if digest(data) != wheels[name]['sha256']:
                raise SystemExit(f'{file} 的指紋和 Pyodide 自己的清單不同')
            source = {'url': SINGLE + file, 'archive': 'pyodide-full', 'member': member}
            version = wheels[name]['version']
        else:
            # Pyodide 沒有收的，只能用不分平台的純 Python 檔；照鎖定檔的網址與指紋取
            pure = [each for each in lock[name]['wheels'] if each['url'].endswith('-none-any.whl')]
            if not pure:
                raise SystemExit(
                    f'{name} 在瀏覽器裡用不了：Pyodide {PYODIDE} 沒有收，也沒有不分平台的檔。'
                    '核心要多依賴一個套件之前，先確認瀏覽器裡有沒有（決策紀錄 0029）'
                )
            file, data = pure[0]['url'].rsplit('/', 1)[1], download(pure[0]['url'])
            if f'sha256:{digest(data)}' != pure[0]['hash']:
                raise SystemExit(f'{file} 的指紋和 uv.lock 不同')
            source, version = {'url': pure[0]['url']}, lock[name]['version']
        files.append(entry(f'{PYODIDE_FOLDER}/{file}', group, name, version, data, **source))

    viewer = members(archives['three-npm'], {f'package/{name}' for name in VIEWER_FILES})
    for name in VIEWER_FILES:
        path = f'{THREE_FOLDER}/{name.removeprefix("build/").removeprefix("examples/jsm/")}'
        data = viewer[f'package/{name}']
        files.append(
            entry(path, 'viewer', 'three', THREE, data, archive='three-npm', member=f'package/{name}')
        )
    for name, version, place in NOTICES:
        data = download(GITHUB + place)
        files.append(
            entry(f'licenses/{name}-{version}.txt', 'notice', name, version, data, url=GITHUB + place)
        )
    return {
        'about': '網頁要帶的第三方檔案與指紋。由 tools/pin_runtime.py 產生，不手改；說明見決策紀錄 0035。',
        'archives': {
            name: {'url': ARCHIVES[name], 'bytes': len(data), 'sha256': digest(data)}
            for name, data in archives.items()
        },
        'files': files,
    }


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description='網頁要帶的第三方檔案：產生或檢查清單')
    parser.add_argument('--check', action='store_true', help='只檢查清單和核心的依賴對不對得上')
    args = parser.parse_args(argv)
    project = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    lock_text = (ROOT / 'uv.lock').read_text(encoding='utf-8')
    if not args.check:
        text = json.dumps(build(project, lock_text), ensure_ascii=False, indent=2) + '\n'
        # 先寫到旁邊再換過去，中斷時不會留下半份清單
        with tempfile.NamedTemporaryFile('w', dir=MANIFEST.parent, encoding='utf-8', delete=False) as stream:
            stream.write(text)
        Path(stream.name).replace(MANIFEST)
        MANIFEST.chmod(0o644)
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    found = problems(manifest, project, lock_text)
    for problem in found:
        print(f'  - {problem}')
    if found:
        print(
            '請執行 uv run python tools/pin_runtime.py 重新產生 apps/making/runtime.json，並把結果一起提交。'
        )
        return 1
    carried = [each for each in manifest['files'] if each['group'] != 'test']
    size = sum(each['bytes'] for each in carried) / 1e6
    print(f'網頁要帶的第三方檔案 {len(carried)} 個，共 {size:.1f} MB，和核心的依賴一致')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
