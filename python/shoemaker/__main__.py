"""讓 ``python -m shoemaker`` 和 ``shoemaker`` 指令做同一件事。"""

import sys

from shoemaker.cli import main

sys.exit(main())
