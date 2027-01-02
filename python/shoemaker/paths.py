"""專案裡的資料放在哪裡。"""

from pathlib import Path


def repo_root() -> Path:
    """這份原始碼所在的專案根目錄。"""
    for parent in Path(__file__).resolve().parents:
        if (parent / 'schema').is_dir() and (parent / 'data' / 'catalog').is_dir():
            return parent
    raise RuntimeError('找不到專案根目錄（要有 schema/ 與 data/catalog/）。請從專案的原始碼執行。')


def schema_path(format_name: str) -> Path:
    """某個格式的 JSON Schema，例如 ``shoemaker.catalog``。"""
    return repo_root() / 'schema' / f'{format_name}.schema.json'


def catalog_dir() -> Path:
    """專案內建的零件與材料目錄。"""
    return repo_root() / 'data' / 'catalog'


def lasts_dir() -> Path:
    """專案內建的示範鞋楦；每支一個子資料夾。"""
    return repo_root() / 'data' / 'lasts'


def soles_dir() -> Path:
    """專案內建的示範鞋底；每個一個子資料夾。"""
    return repo_root() / 'data' / 'soles'


def fonts_dir() -> Path:
    """寫 PDF 用的字型；每個一個子資料夾，旁邊放它自己的授權。"""
    return repo_root() / 'data' / 'fonts'


def library_dir() -> Path:
    """專案內建的素材包所在的資料夾；每個素材包一個子資料夾。"""
    return repo_root() / 'data' / 'library'


def starter_pack_dir() -> Path:
    """起始素材包：示範鞋楦，加上從舊版搬過來的素材。"""
    return library_dir() / 'starter'
