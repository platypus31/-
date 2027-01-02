"""產生示範鞋底套件 ``data/soles/demo-c-road/``，配慢跑鞋型的示範鞋楦。

用法：
    uv run python tools/make_demo_sole.py          # 重新產生
    uv run python tools/make_demo_sole.py --check  # 只檢查是不是最新的

重新產生之後套件的指紋會變，引用它的範例設計檔要跟著換：``npm run example``。

不同的處理器算出來的座標可能差在最後幾位，捨入到千分之一公釐之後幾乎都相同，但不保證。
所以 ``--check`` 不放在 CI 裡；``python/tests/test_sole.py`` 用容差比對。
"""

import sys

from shoemaker.last.charts import load
from shoemaker.paths import repo_root
from shoemaker.sole.demo import build


def main() -> int:
    data = repo_root() / 'data'
    folder = data / 'soles' / 'demo-c-road'
    files = build(load(data / 'lasts' / 'demo-c'), 'sole_democroad', '示範鞋底（配慢跑鞋型的示範鞋楦）')
    if '--check' in sys.argv[1:]:
        stale = [
            name
            for name, content in files.items()
            if not (folder / name).is_file() or (folder / name).read_bytes() != content
        ]
        print(f'和產生的程式不一致：{"、".join(stale)}' if stale else 'data/soles/demo-c-road/ 是最新的')
        return 1 if stale else 0
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (folder / name).write_bytes(content)
        print(f'{name}：{len(content) / 1024:.0f} KB')
    return 0


if __name__ == '__main__':
    sys.exit(main())
