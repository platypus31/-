"""用 Blender 自己執行這一層，不需要專案的開發環境。

    blender --background --python blender/run_in_blender.py -- <成品包的資料夾> --out <輸出的資料夾>

``--`` 後面的參數和 ``python -m shoemaker_blender`` 的一樣。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from shoemaker_blender.cli import main

raise SystemExit(main(sys.argv[sys.argv.index('--') + 1 :] if '--' in sys.argv else []))
