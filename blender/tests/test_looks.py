"""材料類別對到質感：目錄裡的每一種都有著落，參數都在合理的範圍。"""

import json
from dataclasses import fields

import pytest

from shoemaker_blender.looks import CLASSES, FAMILIES, PLAIN, Look, look_for

from .conftest import ROOT

CATALOG = json.loads((ROOT / 'data' / 'catalog' / 'material-classes.json').read_text(encoding='utf-8'))


def test_every_class_in_the_catalog_has_a_look() -> None:
    """目錄加了材料類別，這裡就要決定它看起來像什麼；少了會默默變成預設的樣子。"""
    catalog = {entry['id'] for entry in CATALOG['classes']}
    assert catalog - set(CLASSES) == set()
    assert set(CLASSES) - catalog == set()  # 目錄拿掉的，這裡也不留


def test_every_class_points_at_a_look_that_exists() -> None:
    assert set(CLASSES.values()) <= set(FAMILIES)
    assert PLAIN in FAMILIES
    assert set(FAMILIES) - set(CLASSES.values()) == {PLAIN}  # 沒有人用的質感不留


@pytest.mark.parametrize('name', sorted(FAMILIES))
def test_numbers_are_in_range(name: str) -> None:
    look = FAMILIES[name]
    for field in fields(Look):
        value = getattr(look, field.name)
        if field.name == 'grain':
            if value is not None:
                size, depth = value
                assert 0.05 <= size <= 5  # 公釐：比這個小算圖看不到，比這個大不是「細小的起伏」
                assert 0 < depth <= 0.5
                assert depth < size
        else:
            assert 0 <= value <= 1, field.name


def test_plain_is_what_the_pack_already_looks_like() -> None:
    """預設的質感就是 3D 檔原本的樣子，所以不認得的材料不會變得比較亮或比較暗。"""
    assert FAMILIES[PLAIN] == Look(roughness=0.85)


def test_look_for() -> None:
    assert look_for('mesh') == ('mesh', FAMILIES['mesh'], True)
    assert look_for('tpu-film')[0] == 'film'
    assert look_for(None) == (PLAIN, FAMILIES[PLAIN], True)  # 沒寫材料不算「不認得」
    assert look_for('unobtainium') == (PLAIN, FAMILIES[PLAIN], False)
    assert look_for('') == (PLAIN, FAMILIES[PLAIN], False)


def test_things_that_should_look_different_do() -> None:
    """幾個一眼要看得出差別的：膜比布亮、金屬是金屬、布有絨光。"""
    cloth, film, metal, rubber = (
        look_for(name)[1] for name in ('mesh', 'tpu-film', 'metal', 'rubber-compound')
    )
    assert film.roughness < rubber.roughness < cloth.roughness
    assert film.coat > 0.4
    assert cloth.coat == 0
    assert cloth.sheen > 0
    assert metal.metallic == 1
    assert cloth.metallic == rubber.metallic == 0
