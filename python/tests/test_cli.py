"""指令列：結束代碼與訊息。"""

import json
from pathlib import Path

import pytest

from shoemaker.cli import main
from shoemaker.last import content_hash, fingerprint
from shoemaker.paths import repo_root


def test_catalog_check_passes_on_builtin_catalog(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(['catalog', 'check']) == 0
    assert (
        capsys.readouterr().out
        == '目錄 0.2.0（draft）：零件 110 筆、材料類別 53 個、舊代號 49 個、鞋款 36 種，問題 0 個\n'
    )


def test_catalog_check_lists_problems_and_fails(
    catalog_copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = catalog_copy / 'catalog.json'
    manifest = json.loads(path.read_text(encoding='utf-8'))
    manifest['status'] = 'final'
    path.write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')

    assert main(['catalog', 'check', '--dir', str(catalog_copy)]) == 1
    out = capsys.readouterr().out
    assert '問題 1 個' in out
    assert '  - catalog.json status：值 "final" 不在允許的值裡（draft、released）' in out


def test_missing_folder_is_reported_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(['catalog', 'check', '--dir', str(tmp_path / 'nowhere')]) == 2
    assert capsys.readouterr().err.startswith('沒辦法執行：')


def test_invalid_json_is_reported_without_a_traceback(
    catalog_copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (catalog_copy / 'components.json').write_text('{ not json', encoding='utf-8')
    assert main(['catalog', 'check', '--dir', str(catalog_copy)]) == 2
    assert capsys.readouterr().err.startswith('沒辦法執行：')


def test_top_level_must_be_an_object(catalog_copy: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (catalog_copy / 'components.json').write_text('[]', encoding='utf-8')
    assert main(['catalog', 'check', '--dir', str(catalog_copy)]) == 2
    assert 'components.json 的最外層要是物件' in capsys.readouterr().err


def test_review_in_the_repo_is_up_to_date(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(['catalog', 'review', '--check']) == 0
    assert 'catalog-review.md 是最新的' in capsys.readouterr().out


def test_review_writes_the_file_and_detects_drift(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    output = tmp_path / 'review.md'
    assert main(['catalog', 'review', '--output', str(output), '--check']) == 1
    assert '和目錄資料不一致' in capsys.readouterr().out

    assert main(['catalog', 'review', '--output', str(output)]) == 0
    assert output.read_text(encoding='utf-8') == (repo_root() / 'docs' / 'catalog-review.md').read_text(
        encoding='utf-8'
    )
    assert main(['catalog', 'review', '--output', str(output), '--check']) == 0

    output.write_text(output.read_text(encoding='utf-8') + '手改了一行\n', encoding='utf-8')
    assert main(['catalog', 'review', '--output', str(output), '--check']) == 1


def test_review_refuses_a_broken_catalog(
    catalog_copy: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = catalog_copy / 'legacy-aliases.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    data['aliases'].pop()
    path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    output = tmp_path / 'review.md'
    assert main(['catalog', 'review', '--dir', str(catalog_copy), '--output', str(output)]) == 1
    assert '要先修好才能產生審核清單' in capsys.readouterr().out
    assert not output.exists()


def test_unknown_command_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as stopped:
        main(['catalog', 'explode'])
    assert stopped.value.code == 2


# ── 鞋楦套件


@pytest.fixture
def last_copy(tmp_path: Path) -> Path:
    """一個有資料檔的鞋楦套件，放在暫存資料夾裡，可以放心弄壞。"""
    folder = tmp_path / 'demo'
    folder.mkdir()
    (folder / 'surface.json').write_text('{"vertices": []}\n', encoding='utf-8')
    source = repo_root() / 'fixtures' / 'lasts' / 'fixture' / 'last.json'
    metadata = json.loads(source.read_text(encoding='utf-8'))
    metadata['files'] = [
        {'path': 'surface.json', 'hash': content_hash((folder / 'surface.json').read_bytes())}
    ]
    (folder / 'last.json').write_text(json.dumps(metadata, ensure_ascii=False), encoding='utf-8')
    return folder


def test_last_check_passes_and_prints_the_fingerprint(
    last_copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(['last', 'check', str(last_copy)]) == 0
    assert capsys.readouterr().out == f'demo：沒有問題，指紋 {fingerprint(last_copy)}\n'


def test_last_packages_in_the_repo_are_intact(capsys: pytest.CaptureFixture[str]) -> None:
    root = repo_root()
    folders = [root / 'fixtures' / 'lasts' / 'fixture', *sorted((root / 'data' / 'lasts').iterdir())]
    assert len(folders) == 3
    assert main(['last', 'check', *map(str, folders)]) == 0
    assert capsys.readouterr().out.count('沒有問題') == 3


def test_last_check_notices_a_changed_data_file(last_copy: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (last_copy / 'surface.json').write_text('{"vertices": [[0, 0, 0]]}\n', encoding='utf-8')
    assert main(['last', 'check', str(last_copy)]) == 1
    assert '  - surface.json：內容和清單記的指紋不一樣' in capsys.readouterr().out


def test_last_check_notices_a_missing_data_file(last_copy: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (last_copy / 'surface.json').unlink()
    assert main(['last', 'check', str(last_copy)]) == 1
    assert '  - surface.json：清單裡有，資料夾裡沒有這個檔' in capsys.readouterr().out


def test_last_check_notices_a_file_the_list_does_not_cover(
    last_copy: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (last_copy / 'notes.txt').write_text('不在指紋的保護範圍內', encoding='utf-8')
    assert main(['last', 'check', str(last_copy)]) == 1
    assert '  - notes.txt：資料夾裡有，清單裡沒有列' in capsys.readouterr().out


def test_last_check_notices_a_file_listed_twice(last_copy: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = last_copy / 'last.json'
    metadata = json.loads(path.read_text(encoding='utf-8'))
    metadata['files'] *= 2
    path.write_text(json.dumps(metadata, ensure_ascii=False), encoding='utf-8')
    assert main(['last', 'check', str(last_copy)]) == 1
    assert '  - last.json files：surface.json 列了不只一次' in capsys.readouterr().out


def test_last_check_reports_shape_problems_first(last_copy: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = last_copy / 'last.json'
    metadata = json.loads(path.read_text(encoding='utf-8'))
    metadata['foot'] = 'both'
    path.write_text(json.dumps(metadata, ensure_ascii=False), encoding='utf-8')
    assert main(['last', 'check', str(last_copy)]) == 1
    out = capsys.readouterr().out
    assert 'last.json foot' in out
    assert '指紋不一樣' not in out


def test_last_check_without_metadata_cannot_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(['last', 'check', str(tmp_path)]) == 2
    assert capsys.readouterr().err.startswith('沒辦法執行：')


VALID_SHOE = repo_root() / 'fixtures' / 'shoe' / 'valid' / 'toe-cap.shoe.json'


def test_shoe_check_accepts_the_last_it_is_bound_to(capsys: pytest.CaptureFixture[str]) -> None:
    fixture = repo_root() / 'fixtures' / 'lasts' / 'fixture'
    assert main(['shoe', 'check', '--last', str(fixture), str(VALID_SHOE)]) == 0
    assert '錯誤 0 個' in capsys.readouterr().out


def test_shoe_check_rejects_another_last(capsys: pytest.CaptureFixture[str]) -> None:
    other = repo_root() / 'data' / 'lasts' / 'demo-a'
    assert main(['shoe', 'check', '--last', str(other), str(VALID_SHOE)]) == 1
    out = capsys.readouterr().out
    assert 'toe-cap.shoe.json：鞋楦對不上' in out
    assert '  - 綁定的鞋楦是 last_fixture，這個資料夾裡的是 last_demoa' in out


def test_shoe_check_rejects_another_version_of_the_same_last(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = repo_root() / 'fixtures' / 'lasts' / 'fixture' / 'last.json'
    metadata = json.loads(source.read_text(encoding='utf-8'))
    metadata['name'] += '（改過）'
    (tmp_path / 'last.json').write_text(json.dumps(metadata, ensure_ascii=False), encoding='utf-8')
    assert main(['shoe', 'check', '--last', str(tmp_path), str(VALID_SHOE)]) == 1
    assert '  - 綁定的是 last_fixture 的另一個版本（指紋不一樣）' in capsys.readouterr().out
