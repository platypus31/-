"""Blender 那一層的測試共用的東西。"""

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / 'data' / 'examples' / 'runner.shoe.json'

FakePack = Callable[..., Path]


@pytest.fixture(scope='session')
def example_pack(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """製成核心照文件寫的那一個指令做出來的範例成品包。這一層吃的就是它。"""
    from shoemaker.cli import main

    out = tmp_path_factory.mktemp('blender') / 'runner'
    assert main(['pack', str(RUNNER), '--out', str(out)]) == 0
    return out


@pytest.fixture
def fake_pack(tmp_path: Path) -> FakePack:
    """做一個很小的假成品包：兩個檔加一份清單，指紋是對的。用來試各種壞掉的情況，不需要製成核心。"""

    def make(
        *,
        glb: bytes = b'glTF-not-really',
        rows: Any = None,
        manifest: dict[str, Any] | None = None,
        listed: tuple[str, ...] = ('3d/shoe.glb', 'bom.json'),
    ) -> Path:
        folder = tmp_path / 'pack'
        (folder / '3d').mkdir(parents=True)
        if rows is None:
            rows = [
                {'source': 'parts.a', 'kind': 'part', 'name': '鞋面前片', 'material_class': 'mesh'},
                {
                    'source': 'sole.outsole',
                    'kind': 'sole',
                    'name': '大底',
                    'material_class': 'rubber-compound',
                },
                {'source': 'details.x', 'kind': 'detail', 'name': '車線', 'material_class': None},
            ]
        files = {'3d/shoe.glb': glb, 'bom.json': json.dumps({'rows': rows}, ensure_ascii=False).encode()}
        for name, data in files.items():
            (folder / name).write_bytes(data)
        document = {
            'format': 'shoemaker.pack',
            'version': 0,
            'shoe': {'id': 'shoe_test', 'revision': 3},
            'colorway': 'cw_a',
            'patterns': {'foot': 'left', 'size': 'EU 42'},
            'outputs': [
                {'path': name, 'hash': 'sha256:' + hashlib.sha256(files[name]).hexdigest()} for name in listed
            ],
        } | (manifest or {})
        (folder / 'manifest.json').write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')
        return folder

    return make
