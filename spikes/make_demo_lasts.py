"""產生三支示範鞋楦的套件，寫到 data/lasts/。

執行：uv run --group spikes python -m spikes.make_demo_lasts          重新產生
      uv run --group spikes python -m spikes.make_demo_lasts --check  只檢查檔案是不是最新的

套件的內容（網格、地圖怎麼存）是技術驗證二提出來的草稿，還不是定案的格式。
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from spikes.common.charts import build_charts, charts_document, dump, surface_document
from spikes.common.demo_last import DEMO_LASTS, MORE_LASTS, build

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / 'data' / 'lasts'
SHAPES = {**DEMO_LASTS, **MORE_LASTS}

ABOUT = {
    'demo-a': ('last_demoa', '示範鞋楦 A（運動鞋型）', '42'),
    'demo-b': ('last_demob', '示範鞋楦 B（休閒鞋型）', '38'),
    'demo-c': ('last_democ', '示範鞋楦 C（慢跑鞋型）', '42'),
}
NOTE = (
    '專案自己用參數算出來的外形，只供流程示範。不是掃描的，也不參照任何商業鞋楦；'
    '用它做出來的紙版不能拿去打樣。產生的程式是 spikes/common/demo_last.py。'
)


def package(name: str) -> dict[str, str]:
    mesh = build(SHAPES[name])
    surface = surface_document(mesh)
    surface['measurements'] = {key: round(value, 2) for key, value in mesh.measurements.items()}
    files = {
        'surface.json': dump(surface),
        'charts.json': dump(charts_document(build_charts(mesh))),
    }
    identifier, title, size = ABOUT[name]
    last = {
        'format': 'shoemaker.last',
        'version': 0,
        'id': identifier,
        'name': title,
        'origin': {'kind': 'demo', 'note': NOTE},
        'foot': 'right',
        'size': {'system': 'EU', 'value': size},
        'files': [
            {'path': path, 'hash': 'sha256:' + hashlib.sha256(text.encode('utf-8')).hexdigest()}
            for path, text in sorted(files.items())
        ],
    }
    files['last.json'] = json.dumps(last, ensure_ascii=False, indent=2) + '\n'
    return files


def main() -> None:
    check = '--check' in sys.argv[1:]
    stale = []
    for name in SHAPES:
        folder = TARGET / name
        for path, text in package(name).items():
            target = folder / path
            if target.exists() and target.read_text(encoding='utf-8') == text:
                continue
            stale.append(str(target.relative_to(ROOT)))
            if not check:
                folder.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding='utf-8')
        fingerprint = (
            hashlib.sha256((folder / 'last.json').read_bytes()).hexdigest() if folder.exists() else '—'
        )
        print(f'{name}：套件指紋 sha256:{fingerprint}')
    if check and stale:
        print('這些檔案不是最新的：' + '、'.join(stale))
        raise SystemExit(1)
    print('示範鞋楦是最新的' if not stale else f'更新了 {len(stale)} 個檔案')


if __name__ == '__main__':
    main()
