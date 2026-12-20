"""Inputs (folder, zip, descriptor) and the command line."""

from __future__ import annotations

import json
import subprocess
import sys
import zipfile

import pytest

from obs_corpus_snapshot import UnreadableBundleError, validate
from obs_corpus_snapshot.cli import main

from .conftest import EXAMPLE, codes, issue


def test_zip_with_enclosing_folder(bundle, tmp_path):
    report = validate(bundle.zip(tmp_path / "nested.zip", prefix="swiss-dailies/"))
    assert codes(report) == {"descriptor-invalid"}
    assert "zip the folder's contents" in issue(report, "descriptor-invalid").message


def test_zip_entries_outside_the_archive_are_ignored(bundle, tmp_path):
    path = bundle.zip(tmp_path / "evil.zip")
    with zipfile.ZipFile(path, "a") as z:
        z.writestr("../escaped.txt", "x")
    assert validate(path).valid
    assert not (tmp_path / "escaped.txt").exists()


def test_reports_inside_zip(bundle, tmp_path):
    def linked(report):
        return [(l["resource"], l["linked"]) for l in report.stats["report_links"]]
    report = validate(bundle.zip(tmp_path / "b.zip"))
    assert report.valid and ("source_documents", 2) in linked(report)       # the pages are found in the zip
    (bundle.root / "reports" / "statements" / "doc-002.html").unlink()
    report = validate(bundle.zip(tmp_path / "c.zip"))
    assert report.valid and ("source_documents", 1) in linked(report)       # one has no page: no link, no error


def test_unknown_files_are_ignored(bundle):
    (bundle.root / "README.md").write_text("A snapshot.\n", encoding="utf-8")
    (bundle.root / "data" / "notes.txt").write_text("scratch\n", encoding="utf-8")
    files = [{"path": "README.md", "sharing": "public"}, {"path": "data/notes.txt", "sharing": "restricted"},
             {"path": "reports/", "sharing": "restricted"}]
    bundle.edit(lambda d: d["snapshot"].__setitem__("files", files))
    assert codes(bundle.validate()) == set()


def test_missing_path():
    with pytest.raises(UnreadableBundleError):
        validate("/nonexistent/bundle.zip")


def test_corrupt_zip(tmp_path):
    path = tmp_path / "broken.zip"
    data = (EXAMPLE / "datapackage.json").read_bytes()
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("datapackage.json", data)
    raw = bytearray(path.read_bytes())
    raw[40:60] = b"\x00" * 20  # damage the member data, keep the central directory
    path.write_bytes(bytes(raw))
    with pytest.raises(UnreadableBundleError):
        validate(path)


def test_cli_exit_codes(bundle, tmp_path, capsys):
    assert main([str(bundle.root)]) == 0
    assert "valid (0 errors, 0 warnings)" in capsys.readouterr().out

    assert main([str(tmp_path / "missing.zip")]) == 2
    assert "no such file" in capsys.readouterr().err

    bundle.append_row("inferred_actors", {"id": "actor-4", "canonical_name": "Nobody"})
    assert main([str(bundle.root)]) == 0
    assert main([str(bundle.root), "--strict"]) == 1
    assert main([str(bundle.root), "--strict", "--allow", "actor-without-claims"]) == 0
    capsys.readouterr()

    bundle.set_cell("inferred_actors", "actor-1", "kind", "group")
    assert main([str(bundle.root), "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["valid"] is False
    assert [e["code"] for e in data["errors"]] == ["cell-invalid"]
    assert [w["code"] for w in data["warnings"]] == ["actor-without-claims"]


def test_cli_rejects_unknown_allow_code(bundle):
    with pytest.raises(SystemExit) as e:
        main([str(bundle.root), "--strict", "--allow", "cell-invalid"])
    assert e.value.code == 2


def test_console_script_runs():
    result = subprocess.run(
        [sys.executable, "-m", "obs_corpus_snapshot", str(EXAMPLE), "--strict"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "valid" in result.stdout
