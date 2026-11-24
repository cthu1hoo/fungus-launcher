"""Icon extraction — CLEANUP.md 3.3.

``extract_icon_from_exe`` replaces two near-identical blocks in
``add_game_dialog``.  The distinction between "this executable has no icons"
and "icoextract failed" is what decides whether the caller resets its preview,
so both paths are covered.
"""

from unittest.mock import patch

import pytest

from fungus.shortcuts import extract_icon_from_exe


@pytest.fixture()
def paths(tmp_path):
    """Return (exe, ico_dest, png_dest) paths under a temp directory."""
    exe = tmp_path / "game.exe"
    exe.write_bytes(b"MZ")
    return str(exe), str(tmp_path / "out.ico"), str(tmp_path / "out.png")


class TestExtractIconFromExe:
    def test_success_writes_png_and_removes_ico(self, tmp_path, paths):
        exe, ico, png = paths
        payload = tmp_path / "payload.png"
        payload.write_bytes(b"png-bytes")

        def fake_open(src):
            class _Img:
                def save(self, dst):
                    with open(payload, "rb") as s, open(dst, "wb") as d:
                        d.write(s.read())

            assert src == ico
            return _Img()

        with patch("fungus.shortcuts.subprocess.run") as run, \
                patch("fungus.shortcuts.Image.open", side_effect=fake_open):
            run.return_value = type("R", (), {"returncode": 0, "stderr": ""})()
            result = extract_icon_from_exe(exe, ico, png)

        assert result.png_path == png
        assert result.no_icons is False
        assert (tmp_path / "out.png").read_bytes() == b"png-bytes"
        assert not (tmp_path / "out.ico").exists()

    def test_no_icons_reports_no_icons(self, paths):
        exe, ico, png = paths

        with patch("fungus.shortcuts.subprocess.run") as run:
            run.return_value = type(
                "R", (), {"returncode": 1, "stderr": "NoIconsAvailableError: nope"}
            )()
            result = extract_icon_from_exe(exe, ico, png)

        assert result.png_path is None
        assert result.no_icons is True

    def test_pe_format_error_reports_no_icons(self, paths):
        exe, ico, png = paths

        with patch("fungus.shortcuts.subprocess.run") as run:
            run.return_value = type(
                "R", (), {"returncode": 1, "stderr": "PEFormatError: bad header"}
            )()
            result = extract_icon_from_exe(exe, ico, png)

        assert result.png_path is None
        assert result.no_icons is True

    def test_other_failure_is_not_no_icons(self, paths):
        exe, ico, png = paths

        with patch("fungus.shortcuts.subprocess.run") as run:
            run.return_value = type(
                "R", (), {"returncode": 1, "stderr": "FileNotFoundError: icoextract"}
            )()
            result = extract_icon_from_exe(exe, ico, png)

        assert result.png_path is None
        assert result.no_icons is False

    def test_exe_path_is_passed_as_an_argv_entry(self, paths):
        """The path must never be interpolated into a shell string (1.11)."""
        _exe, ico, png = paths
        tricky = _exe.replace("game.exe", "weird $(touch pwned).exe")

        with patch("fungus.shortcuts.subprocess.run") as run:
            run.return_value = type("R", (), {"returncode": 1, "stderr": "x"})()
            extract_icon_from_exe(tricky, ico, png)
            args = run.call_args.args[0]

        assert args == ["icoextract", tricky, ico]
        assert run.call_args.kwargs.get("shell") is not True
