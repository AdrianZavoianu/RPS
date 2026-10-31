"""RPS-owned import receipts for the CGK v1 store's single-writer staging area."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib
from typing import Any, TypedDict

from database.models import Project, ResultSet
from services.import_models import ImportMappings
from services.project_service import ProjectContext
from services.result_package import _integral_floats, is_legacy

logger = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]
SCHEMA_VERSION = "rps.import-receipt.v1"
WORKBOOK_MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SHA256 = re.compile(r"[0-9a-f]{64}\Z")


class RowCount(TypedDict):
    imported: int
    skipped: int


RowCounts = dict[str, RowCount]


def _check_keys(value: Any) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError("D5 requires string object keys")
            _check_keys(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _check_keys(item)


def d5_bytes(value: Any) -> bytes:
    """Encode every key, including `digest`, using the pinned GEO/CGK D5 rules."""
    _check_keys(value)
    return json.dumps(
        _integral_floats(value),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def d5_digest(value: Any) -> str:
    """Return SHA-256 of the complete D5 representation."""
    return hashlib.sha256(d5_bytes(value)).hexdigest()


def _object(pairs: list[tuple[str, Any]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _nonfinite(value: str) -> None:
    raise ValueError(f"Non-finite JSON number: {value}")


def _read_json(path: Path) -> Any:
    return json.loads(
        path.read_text(encoding="utf-8"), object_pairs_hook=_object, parse_constant=_nonfinite
    )


def configured_store(store_dir: Path | None) -> Path | None:
    """Resolve and validate the store without opening or creating a database."""
    selected = store_dir if store_dir is not None else os.environ.get("SIP_PROJECT_STORE")
    if selected is None or selected == "":
        return None
    store = Path(selected)
    pointer = store / "project.json"
    try:
        document = _read_json(pointer)
    except (OSError, ValueError) as error:
        raise ValueError(f"Invalid SIP project store: cannot read {pointer}: {error}") from error
    if (
        not isinstance(document, dict)
        or set(document) != {"schema_version", "identity"}
        or document["schema_version"] != "cgk.store.v1"
        or not isinstance(document["identity"], str)
        or not SHA256.fullmatch(document["identity"])
    ):
        raise ValueError(
            f"Invalid SIP project store: {pointer} must contain exactly "
            "schema_version 'cgk.store.v1' and a lowercase SHA-256 identity"
        )
    identity = store / "exchange" / f"{document['identity']}.json"
    if not identity.is_file():
        raise ValueError(f"Invalid SIP project store: identity record does not exist: {identity}")
    return store


def _producer() -> dict:
    with (ROOT / "pyproject.toml").open("rb") as source:
        version = tomllib.load(source)["project"]["version"]
    commit = None
    try:
        # A command-local trust entry for this checkout; no Git config/history writes.
        result = subprocess.run(
            ["git", "-c", f"safe.directory={ROOT.as_posix()}", "rev-parse", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
        )
        candidate = result.stdout.strip()
        if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", candidate):
            commit = candidate
    except (OSError, subprocess.SubprocessError):
        logger.debug("Checkout commit unavailable for import receipt")
    return {"app": "rps", "version": version, "commit": commit}


def build_receipt(
    document: dict,
    workbook: bytes,
    *,
    project: dict | None,
    result_sets: list[dict],
    rows: RowCounts,
    refusal: str | None,
) -> dict:
    """Build the producer payload; database identities are observations, never inferred."""
    legacy = is_legacy(document)
    package_digest = None if legacy else document.get("digest")
    refs = [
        {
            "ref": {
                "kind": "artifact",
                "sha256": hashlib.sha256(workbook).hexdigest(),
                "media": WORKBOOK_MEDIA,
            },
            "relation": "artifact",
        }
    ]
    # A refused document can lack a usable native identity. Keep its declaration
    # in the payload, but do not fabricate a digest or emit an invalid reference.
    if isinstance(package_digest, str) and SHA256.fullmatch(package_digest):
        refs.append(
            {
                "ref": {
                    "kind": "native",
                    "app": "rps",
                    "scheme": "result-package",
                    "id": None,
                    "digest": package_digest,
                    "digest_contract": "rps-package-v0",
                },
                "relation": "corresponds",
            }
        )
    if refusal is not None:
        project, result_sets, rows = None, [], {}
        outcome = "refused"
    else:
        if project is None:
            raise ValueError("A successful import receipt requires a project")
        outcome = "partial" if any(count["skipped"] for count in rows.values()) else "complete"
        for result_set in result_sets:
            refs.append(
                {
                    "ref": {
                        "kind": "native",
                        "app": "rps",
                        "scheme": "result-set",
                        "id": f"{project['slug']}/{result_set['name']}",
                        "digest": None,
                        "digest_contract": None,
                    },
                    "relation": "output",
                }
            )
    return {
        "schema_version": SCHEMA_VERSION,
        "producer": _producer(),
        "created_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "inputs": [],
        "refs": refs,
        "package": {
            "schema_version": None if legacy else document["schema_version"],
            "digest": package_digest,
            "producer": deepcopy(document.get("producer")),
            "provenance": deepcopy(document.get("provenance")),
        },
        "rps_project": deepcopy(project),
        "result_sets": deepcopy(result_sets),
        "rows": deepcopy(rows),
        "outcome": outcome,
        "refusal": refusal,
    }


def _reuse_creation_time(store: Path, receipt: dict) -> dict:
    """Reuse the first observation for identical receipts, including after publishing."""
    comparison = {key: value for key, value in receipt.items() if key != "created_utc"}
    for directory in (store / "staging" / "exchange", store / "exchange"):
        for path in sorted(directory.glob("*.json")):
            try:
                existing = _read_json(path)
            except ValueError:
                # Other producers may have refused files awaiting attention in staging.
                continue
            if not isinstance(existing, dict):
                continue
            if {
                key: value for key, value in existing.items() if key != "created_utc"
            } != comparison:
                continue
            timestamp = existing.get("created_utc")
            if not isinstance(timestamp, str):
                raise ValueError(f"Existing import receipt has no UTC creation time: {path}")
            parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
            if parsed.utcoffset() != timezone.utc.utcoffset(None):
                raise ValueError(f"Existing import receipt has invalid UTC creation time: {path}")
            if path.stem != d5_digest(existing) or path.read_bytes() != d5_bytes(existing):
                raise ValueError(
                    f"Existing import receipt is not canonical or has wrong digest: {path}"
                )
            return existing
    return receipt


def _stage_files(files: list[tuple[Path, bytes]]) -> None:
    """Create a complete pair, rolling back only our new files on handled failures.

    CGK v1 permits one writer per store. Preflight both immutable destinations,
    prepare complete temporary files, then publish artifact first and receipt last.
    """
    pending: list[tuple[Path, bytes]] = []
    temporary: list[tuple[Path, Path]] = []
    created: list[Path] = []
    try:
        for path, content in files:
            if path.exists():
                if path.read_bytes() != content:
                    raise FileExistsError(
                        f"Staged file already exists with different bytes: {path}"
                    )
            else:
                pending.append((path, content))
        for path, content in pending:
            path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as file:
                temporary.append((Path(file.name), path))
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
        for source, destination in temporary:
            # The preflight is sufficient under the contract's single-writer rule.
            os.replace(source, destination)
            created.append(destination)
    except Exception:
        for path in reversed(created):
            path.unlink()
        raise
    finally:
        for source, _ in temporary:
            source.unlink(missing_ok=True)


def stage_receipt(store: Path, receipt: dict, workbook: bytes) -> Path:
    """Stage canonical receipt and exact workbook bytes, accepting identical retries."""
    artifact_digest = hashlib.sha256(workbook).hexdigest()
    artifact_ref = receipt["refs"][0]
    if artifact_ref != {
        "ref": {"kind": "artifact", "sha256": artifact_digest, "media": WORKBOOK_MEDIA},
        "relation": "artifact",
    }:
        raise ValueError("Receipt artifact reference does not match the imported workbook")
    receipt = _reuse_creation_time(store, receipt)
    path = store / "staging" / "exchange" / f"{d5_digest(receipt)}.json"
    artifact = store / "staging" / "artifacts" / f"{artifact_digest}.xlsx"
    _stage_files([(artifact, workbook), (path, d5_bytes(receipt))])
    logger.info("Import receipt staged: %s", path)
    return path


def stage_import_receipt(
    store: Path,
    document: dict,
    workbook: bytes,
    *,
    context: ProjectContext | None = None,
    mappings: ImportMappings | None = None,
    rows: RowCounts | None = None,
    refusal: str | None = None,
) -> Path:
    """Observe the created rows, build the receipt, and stage it with the workbook."""
    project = None
    result_sets = []
    if refusal is None:
        if context is None or mappings is None or rows is None:
            raise ValueError(
                "A successful import receipt requires context, mappings and row counts"
            )
        with context.session() as session:
            record = session.query(Project).filter_by(id=mappings.project_id).one()
            project = {"id": record.id, "name": record.name, "slug": context.slug}
            ids = list(mappings.result_set_mapping.values())
            for record in (
                session.query(ResultSet).filter(ResultSet.id.in_(ids)).order_by(ResultSet.id)
            ):
                result_sets.append(
                    {"id": record.id, "name": record.name, "analysis_type": record.analysis_type}
                )
    receipt = build_receipt(
        document,
        workbook,
        project=project,
        result_sets=result_sets,
        rows=rows or {},
        refusal=refusal,
    )
    return stage_receipt(store, receipt, workbook)
