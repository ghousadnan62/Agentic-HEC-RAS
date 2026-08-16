"""Ras.exe discovery order and version parsing (pure Python)."""
from hecras_mcp import config


def test_explicit_path_wins_when_it_exists(tmp_path, monkeypatch):
    exe = tmp_path / "7.0.1" / "Ras.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    monkeypatch.delenv(config.ENV_VAR, raising=False)
    assert config.find_ras_exe(str(exe)) == str(exe)
    assert config.find_ras_exe(str(tmp_path / "missing.exe")) is None
    assert config.ras_version_of(str(exe)) == "7.0.1"


def test_env_var_is_used(tmp_path, monkeypatch):
    exe = tmp_path / "6.6" / "Ras.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    monkeypatch.setenv(config.ENV_VAR, str(exe))
    assert config.find_ras_exe() == str(exe)


def test_newest_version_folder_wins(tmp_path, monkeypatch):
    for v in ("6.6", "7.0", "7.0.1", "6.7 Beta 5"):
        (tmp_path / v).mkdir()
        (tmp_path / v / "Ras.exe").write_bytes(b"MZ")
    monkeypatch.delenv(config.ENV_VAR, raising=False)
    monkeypatch.setattr(config, "_SEARCH_ROOTS", (tmp_path,))
    assert config.find_ras_exe().endswith("7.0.1\\Ras.exe") or config.find_ras_exe().endswith("7.0.1/Ras.exe")


def test_none_when_nothing_installed(tmp_path, monkeypatch):
    monkeypatch.delenv(config.ENV_VAR, raising=False)
    monkeypatch.setattr(config, "_SEARCH_ROOTS", (tmp_path / "nowhere",))
    assert config.find_ras_exe() is None
    assert config.ras_version_of(None) is None
