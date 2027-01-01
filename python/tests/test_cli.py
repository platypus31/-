"""指令列：結束代碼與訊息。"""

import json
from pathlib import Path

import pytest

from shoemaker.cli import main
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
