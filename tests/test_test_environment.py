"""Verification defaults must isolate temporary files without overriding CLI intent."""
from pathlib import Path
from types import SimpleNamespace

from conftest import _test_root, pytest_configure


def test_default_fixture_directory_is_inside_unique_session_workspace(tmp_path, request):
    config = SimpleNamespace(option=SimpleNamespace(basetemp=None))
    pytest_configure(config)
    assert Path(config.option.basetemp) == _test_root / "pytest"
    # Actual fixtures honor either that default or an explicit CLI override.
    selected_root = Path(request.config.option.basetemp).resolve()
    assert tmp_path.is_relative_to(selected_root)
    assert tmp_path.parent == selected_root


def test_explicit_basetemp_is_not_overridden():
    explicit = str(Path("operator-selected-fixtures"))
    config = SimpleNamespace(option=SimpleNamespace(basetemp=explicit))
    pytest_configure(config)
    assert config.option.basetemp == explicit
