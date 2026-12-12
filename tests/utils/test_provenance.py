"""Code and dependency identity (utils/provenance.py, docs/PLAN-portable-data.md P5)."""

from __future__ import annotations

import json
from pathlib import Path
import platform
import subprocess

import pytest

from utils import provenance
from utils.provenance import (
    checkout_state,
    environment_matches_lock,
    file_source,
    frozen_identity,
    lock_sha256,
    source_identity,
    write_build_identity,
)

LOCK = {"_meta": {"requires": {"python_version": "3.11"}}, "default": {}, "develop": {}}


def git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=RPS test", "-c", "user.email=rps-test@example.invalid", *args],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout


@pytest.fixture
def no_outer_repository(tmp_path, monkeypatch):
    """Git must not find a repository above the test folders."""
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))


@pytest.fixture
def checkout(tmp_path, no_outer_repository) -> Path:
    root = tmp_path / "rps"
    (root / "src").mkdir(parents=True)
    (root / "docs").mkdir()
    (root / "src" / "main.py").write_text("print('rps')\n", encoding="utf-8")
    (root / "pyproject.toml").write_text('[project]\nversion = "9.9.9"\n', encoding="utf-8")
    (root / "Pipfile.lock").write_text(json.dumps(LOCK), encoding="utf-8")
    (root / "docs" / "notes.md").write_text("notes\n", encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "initial")
    return root


def _stage_source(root):
    (root / "src" / "main.py").write_text("print('changed')\n", encoding="utf-8")
    git(root, "add", "src/main.py")


def _unstaged_lock(root):
    (root / "Pipfile.lock").write_text(json.dumps({**LOCK, "default": {"x": {}}}), "utf-8")


def _untracked_source(root):
    (root / "src" / "new_module.py").write_text("x = 1\n", encoding="utf-8")


def _unrelated_changes(root):
    (root / "docs" / "notes.md").write_text("edited\n", encoding="utf-8")
    (root / "docs" / "draft.md").write_text("new\n", encoding="utf-8")


@pytest.mark.parametrize(
    ("change", "dirty"),
    [
        (None, False),
        (_stage_source, True),
        (_unstaged_lock, True),
        (_untracked_source, True),
        (_unrelated_changes, False),
    ],
)
def test_checkout_commit_and_dirty_state(checkout, change, dirty):
    head = git(checkout, "rev-parse", "HEAD").strip()
    if change is not None:
        change(checkout)

    assert checkout_state(checkout) == (head, dirty)


def test_no_checkout_is_unknown_not_clean(tmp_path, no_outer_repository):
    root = tmp_path / "plain"
    (root / "src").mkdir(parents=True)

    assert checkout_state(root) == (None, None)


def test_an_unrelated_repository_above_the_source_is_not_its_checkout(checkout):
    inner = checkout / "docs" / "vendored-rps"
    (inner / "src").mkdir(parents=True)

    assert checkout_state(inner) == (None, None)


def test_missing_git_is_unknown(checkout, monkeypatch):
    def no_git(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(provenance.subprocess, "run", no_git)

    assert checkout_state(checkout) == (None, None)


def test_lock_hash_ignores_line_endings(tmp_path):
    text = json.dumps(LOCK, indent=4)
    lf, crlf = tmp_path / "lf.lock", tmp_path / "crlf.lock"
    lf.write_bytes(text.encode("utf-8"))
    crlf.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))

    assert lock_sha256(lf) == lock_sha256(crlf)
    lf.write_bytes(text.replace("3.11", "3.12").encode("utf-8"))
    assert lock_sha256(lf) != lock_sha256(crlf)  # content still counts


PYTHON = platform.python_version()


@pytest.mark.parametrize(
    ("lock", "installed", "expected"),
    [
        ({"default": {"pandas": {"version": "==3.0.3"}}}, {"pandas": "3.0.3"}, True),
        ({"default": {"pandas": {"version": "==3.0.3"}}}, {"pandas": "3.0.2"}, False),
        ({"default": {"pandas": {"version": "==3.0.3"}}}, {}, False),
        (
            {"default": {"pywin": {"version": "==1", "markers": "python_version < '3.0'"}}},
            {},
            True,  # the marker excludes it on this interpreter
        ),
        ({"default": {"local": {"path": "."}}}, {}, None),
        ({"_meta": {"requires": {"python_full_version": "2.7.18"}}, "default": {}}, {}, False),
        ({"_meta": {"requires": {"python_full_version": PYTHON}}, "default": {}}, {}, True),
    ],
)
def test_environment_drift_is_detected(lock, installed, expected):
    assert environment_matches_lock(lock, installed.get) is expected


def test_this_checkout_runs_in_its_locked_environment():
    identity = provenance.code_identity()

    assert identity.rps_version == provenance.rps_version(provenance.ROOT)
    assert identity.environment_verified is True
    assert identity.python_version == PYTHON
    assert identity.lock_sha256 == lock_sha256(provenance.ROOT / "Pipfile.lock")
    assert identity.code_commit is None or provenance.COMMIT.fullmatch(identity.code_commit)


def test_frozen_build_reports_the_identity_of_its_build_checkout(tmp_path):
    dist = tmp_path / "RPS"
    dist.mkdir()
    (dist / "pyproject.toml").write_bytes((provenance.ROOT / "pyproject.toml").read_bytes())

    built = write_build_identity(provenance.ROOT, dist / provenance.BUILD_IDENTITY)
    frozen = frozen_identity(dist)

    assert (frozen.rps_version, frozen.code_commit, frozen.code_dirty, frozen.lock_sha256) == (
        built.rps_version,
        built.code_commit,
        built.code_dirty,
        built.lock_sha256,
    )
    assert frozen.environment_verified is None  # the bundle is not checked at runtime
    recorded = json.loads((dist / provenance.BUILD_IDENTITY).read_text(encoding="utf-8"))
    assert recorded["build_environment_verified"] is True


def test_frozen_build_without_its_identity_records_unknowns(tmp_path):
    (tmp_path / "pyproject.toml").write_bytes((provenance.ROOT / "pyproject.toml").read_bytes())

    identity = frozen_identity(tmp_path)

    assert (identity.code_commit, identity.code_dirty, identity.lock_sha256) == (None, None, None)
    assert identity.environment_verified is None


def test_a_build_from_a_drifted_environment_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(provenance, "_installed_version", lambda name: "0")

    with pytest.raises(RuntimeError, match="does not match Pipfile.lock"):
        write_build_identity(provenance.ROOT, tmp_path / provenance.BUILD_IDENTITY)
    assert not (tmp_path / provenance.BUILD_IDENTITY).exists()


def test_source_identity_of_a_checkout(checkout):
    identity = source_identity(checkout, installed=lambda name: None)

    assert identity.rps_version == "9.9.9"
    assert identity.code_commit == git(checkout, "rev-parse", "HEAD").strip()
    assert identity.code_dirty is False
    assert identity.lock_sha256 == lock_sha256(checkout / "Pipfile.lock")
    assert identity.environment_verified is True  # empty default section


def test_a_source_is_recorded_by_name_and_content_hash_without_its_folder(tmp_path):
    workbook = tmp_path / "private" / "Tower DES.xlsx"
    workbook.parent.mkdir()
    workbook.write_bytes(b"abc")

    assert file_source(workbook) == {
        "name": "Tower DES.xlsx",
        # SHA-256 of b"abc" (FIPS 180-2 test vector)
        "sha256": "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
    }
