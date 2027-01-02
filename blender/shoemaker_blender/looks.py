"""每一種材料看起來是什麼樣子。

零件表只說材料的「類別」（目錄 ``material-classes.json`` 的代號）。這裡把類別歸成幾種質感，每種質感是
一組算圖用的參數。這些數字只影響畫面，不影響尺寸；是照常見的樣子調的，不是量出來的。

目錄加了新的類別、這裡還沒有時，用 ``PLAIN``（和 3D 檔原本的樣子相同），並且在報告裡說；
``blender/tests`` 有一個測試擋「目錄有、這裡沒有」。
"""

from dataclasses import dataclass

__all__ = ['CLASSES', 'FAMILIES', 'PLAIN', 'Look', 'look_for']


@dataclass(frozen=True, slots=True)
class Look:
    """一種質感。除了 ``grain`` 都是 0 到 1。"""

    roughness: float
    """粗糙：0 是鏡面，1 是完全不反光。"""
    sheen: float = 0.0
    """布料邊緣那一層絨光。"""
    coat: float = 0.0
    """表面的一層亮膜（膜、亮面的合成皮、碳纖板）。"""
    coat_roughness: float = 0.1
    metallic: float = 0.0
    subsurface: float = 0.0
    """光透進去一點再出來（泡棉、矽膠）。"""
    grain: tuple[float, float] | None = None
    """表面細小的起伏：顆粒大約多大、起伏多深，都是公釐。沒有就是平的。"""


PLAIN = 'plain'

FAMILIES: dict[str, Look] = {
    PLAIN: Look(roughness=0.85),
    'woven': Look(roughness=0.88, sheen=0.5, grain=(0.5, 0.04)),
    'mesh': Look(roughness=0.92, sheen=0.4, grain=(1.2, 0.12)),
    'knit': Look(roughness=0.95, sheen=0.6, grain=(0.9, 0.10)),
    'webbing': Look(roughness=0.8, sheen=0.3, grain=(0.7, 0.08)),
    'nonwoven': Look(roughness=0.95, sheen=0.3, grain=(0.6, 0.05)),
    'suede': Look(roughness=0.92, sheen=0.8, grain=(0.25, 0.02)),
    'leather': Look(roughness=0.55, coat=0.1, coat_roughness=0.4, grain=(0.8, 0.03)),
    'coated-leather': Look(roughness=0.45, coat=0.25, coat_roughness=0.3, grain=(0.9, 0.02)),
    'film': Look(roughness=0.3, coat=0.6, coat_roughness=0.15),
    'plastic': Look(roughness=0.4, coat=0.2, coat_roughness=0.2),
    'elastomer': Look(roughness=0.5, coat=0.1, coat_roughness=0.3),
    'foam': Look(roughness=0.75, subsurface=0.15, grain=(0.35, 0.02)),
    'soft-foam': Look(roughness=0.9, subsurface=0.1, grain=(0.6, 0.05)),
    'gel': Look(roughness=0.35, coat=0.3, coat_roughness=0.2, subsurface=0.2),
    'rubber': Look(roughness=0.7, grain=(0.4, 0.015)),
    'composite': Look(roughness=0.25, coat=0.8, coat_roughness=0.08, grain=(2.0, 0.01)),
    'board': Look(roughness=0.9, grain=(0.8, 0.03)),
    'cork': Look(roughness=0.9, grain=(1.5, 0.08)),
    'membrane': Look(roughness=0.6),
    'reflective': Look(roughness=0.25, metallic=0.9),
    'metal': Look(roughness=0.3, metallic=1.0),
}
"""質感的代號 → 參數。"""

CLASSES: dict[str, str] = {
    # 纖維與織物
    'polyester': 'woven',
    'nylon': 'woven',
    'cotton': 'woven',
    'elastane': 'knit',
    'aramid': 'woven',
    'uhmwpe': 'woven',
    'nonwoven': 'nonwoven',
    'microfiber': 'suede',
    'mesh': 'mesh',
    'knit': 'knit',
    'webbing': 'webbing',
    'thread': 'woven',
    # 熱塑性塑膠與彈性體
    'tpu': 'elastomer',
    'pu': 'elastomer',
    'pa': 'plastic',
    'pom': 'plastic',
    'tpr': 'elastomer',
    'pe': 'plastic',
    'pp': 'plastic',
    'pvc': 'plastic',
    'tpe': 'elastomer',
    'tpee': 'elastomer',
    # 泡棉與緩震材料
    'eva-foam': 'foam',
    'pu-foam': 'soft-foam',
    'pe-foam': 'foam',
    'open-cell-pu-foam': 'soft-foam',
    'microcellular-pu': 'foam',
    'tpu-foam': 'foam',
    'peba-foam': 'foam',
    'tpee-foam': 'foam',
    'rubber-foam': 'foam',
    'silicone': 'gel',
    # 橡膠與鞋底材料
    'nr': 'rubber',
    'sbr': 'rubber',
    'br': 'rubber',
    'nbr': 'rubber',
    'epdm': 'rubber',
    'carbon-rubber': 'rubber',
    'rubber-compound': 'rubber',
    # 板材、複合材料與特殊材料
    'carbon-fiber-composite': 'composite',
    'fiberglass-composite': 'composite',
    'fiberboard': 'board',
    'leather-fiberboard': 'board',
    'thermoplastic-sheet': 'plastic',
    'cork': 'cork',
    'eptfe': 'membrane',
    'pu-membrane': 'membrane',
    'tpu-film': 'film',
    'hot-melt-film': 'film',
    'reflective': 'reflective',
    'metal': 'metal',
    # 皮革與合成皮
    'synthetic-leather': 'coated-leather',
    'leather': 'leather',
}
"""材料類別的代號 → 質感的代號。"""


def look_for(material_class: str | None) -> tuple[str, Look, bool]:
    """這個材料類別用哪一種質感：代號、參數、認不認得這個類別。

    沒有寫材料（``None``）或不認得的類別用 ``PLAIN``；只有「寫了但不認得」才算不認得。
    """
    family = CLASSES.get(material_class) if material_class is not None else None
    if family is None:
        return PLAIN, FAMILIES[PLAIN], material_class is None
    return family, FAMILIES[family], True
