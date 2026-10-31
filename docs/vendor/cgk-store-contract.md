# CGK project store — contract v1

The authoritative contract for the SIP project store: one directory per engineering project,
holding immutable records and artefacts from every application, written only through CGK, read as
a graph. Source of the decisions: the SGL Vault note *Structure Graph and Project Store Plan*
(owner decisions U16–U30, 2026-11-01) and ADR-0015 *The structure graph lives in the SIP project
store*. This file is the contract; the Vault notes explain why.

CGK owns this layout, the envelope, the reference and relation vocabulary, the core `cgk.*` record
types, the store operations, the index and the queries. **CGK owns no engineering schema**: the
payload of every producer record (`dex.*`, `geo.*`, `sectionlab.*`, `ops.*`, `rps.*`, `vla.*`,
`calcnotes.*`) is defined and validated by its producer. Core validation checks shape, references,
relations and digests; it never implies engineering equivalence, acceptance or trust.

Stability: v1 is new. Until the first store holds owner data, a change here is a reviewed edit of
this file plus its fixtures; afterwards a change is a new version beside v1.

## 1. Layout

```
<store>/
  project.json                 pointer to the project-identity record (written once)
  exchange/<sha256>.json       immutable records; <sha256> = D5 digest of the parsed record
  artifacts/<sha256>.<ext>     immutable payloads; <sha256> = SHA-256 of the file bytes
  staging/exchange/<sha256>.json    producer drops awaiting `cgk store import`
  staging/artifacts/<sha256>.<ext>  producer drops awaiting `cgk store import`
  .index/                      disposable query engine; never part of the store's content
```

- The store root is chosen by the user: `--store DIR` on every command, or the environment
  variable `SIP_PROJECT_STORE`. `SIP_EXCHANGE_DIR` keeps its ADR-0014 meaning for flat exchange
  directories.
- `project.json` is exactly `{"schema_version": "cgk.store.v1", "identity": "<sha256>"}` where
  `<sha256>` names a `cgk.project-identity.v1` record in `exchange/`. It is written once by
  `cgk store init` and never rewritten. It selects no engineering state.
- `exchange/` is an ADR-0014 exchange directory: flat, create-only, `<sha256>.json`. The existing
  `cgk index DIR` and its readers work on it unchanged.
- `artifacts/`: identity is the SHA-256 of the bytes; the extension is lower-case
  `[a-z0-9]{1,10}` and determines the media type (§1.1). One file per digest: putting bytes whose
  digest already exists returns the existing artifact, whatever the extension.
- `staging/` is the **intermediary state** for producers that cannot call CGK in-process (the
  Windows applications in this programme, owner decision U29). Producers write there with the
  naming rules of `exchange/` and `artifacts/`; only `cgk store import` publishes. Queries never
  read `staging/`. A staged file is removed once published (or found already present); a refused
  file stays with its reason reported.
- One writer per store at a time. Concurrent writers are unsupported in v1.

### 1.1 Artefact media types

| Extension | Media type |
|---|---|
| `ifc` | `application/x-step` |
| `png` | `image/png` |
| `jpg`, `jpeg` | `image/jpeg` |
| `pdf` | `application/pdf` |
| `svg` | `image/svg+xml` |
| `json` | `application/json` |
| `csv` | `text/csv` |
| `txt` | `text/plain` |
| `xlsx` | `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` |
| `dxf` | `image/vnd.dxf` |

Any other extension is refused. An `artifact` reference's `media` must equal its file's media.

## 2. Encoding and digest contracts

Records are parsed strictly (`cgk._json.read_json`: duplicate keys and non-finite constants
refused) and identified by **D5**: `cgk.jsonio.digest`, the SHA-256 of `canonical_bytes` — UTF-8,
sorted keys, compact separators, integral floats written as integers (`-0.0` as `0`), non-finite
numbers and non-string keys refused. It is GEO's encoder (pinned `v0.7.0`), not RFC 8785. The
store writes `canonical_bytes` exactly; staged files may use any formatting and are re-encoded on
import.

Every digest in a reference names its **digest contract**. Native identities are never rehashed.

| `digest_contract` | Meaning | Verified by |
|---|---|---|
| `d5` | `cgk.jsonio.digest` of the parsed JSON value | CGK |
| `raw-sha256` | SHA-256 of a file's bytes | CGK |
| `rps-package-v0` | D5 of an `rps.result-package.v0` document **without its top-level `digest` key** (RPS `src/services/result_package.py:42-61` @ `30a1c93`; the document's own `digest` field holds it) | CGK, when the package file is an artefact |
| `ops-content-hash` | OPS `AnalyticalModel.content_hash()` | OPS (recorded, not recomputed) |
| `vla-frozen` | VLA's frozen `vla_digest` encoder | VLA (recorded, not recomputed) |
| `dex-manifest` | SHA-256 of a DEX artefact's `manifest.json` bytes (a frozen revision is identified this way) | DEX (recorded, not recomputed) |

A producer that computes D5 outside CGK (U29) keeps a local encoder with a parity test that
reproduces every digest in CGK's `tests/fixtures/geo_digest_cases.json`, vendored with its `.source`.

## 3. Envelope v1

Every **new** record type carries:

| Field | Rule |
|---|---|
| `schema_version` | `<prefix>.<name>.v<N>`, the prefix naming the contract owner (`dex`, `geo`, `sectionlab`, `ops`, `rps`, `vla`, `calcnotes`, `cgk`); never reuse an id |
| `producer` | `{"app": str, "version": str, "commit": str or null}` — the writing application; `commit` is a hex Git commit or null |
| `created_utc` | RFC 3339 UTC, `Z` or `+00:00` |
| `inputs` | `[{"sha256": <D5>, "schema_version": str}]` — the records this record was derived from (relation `input`); deterministic order |
| `refs` | optional: `[{"ref": <reference §4>, "relation": <relation §5>}]` |

These five keys are reserved; the producer's payload uses any other top-level keys. Frozen types
(`geo.*` v0.7.0, `vla.*`, `sectionlab.section/0.1`, `geo.model.section.v1`, `cal.*`) keep their
shapes, gain nothing, and are read through the existing adapters (`cgk.exchange`).
`rps.result-package.v0` is not a record: it is stored as an artefact and referenced natively.

## 4. References

Strict JSON objects; unknown keys are refused.

| `kind` | Keys | Notes |
|---|---|---|
| `record` | `sha256` (D5), `schema_version` | a record in `exchange/` |
| `artifact` | `sha256` (raw), `media` | a file in `artifacts/` |
| `ifc-element` | `global_id` (22 characters `[0-9A-Za-z_$]`), `ifc` (an `artifact` reference to the IFC file revision), `fingerprint` (64 hex or null) | an occurrence in a particular IFC revision |
| `native` | `app`, `scheme`, `id` (str or null), `digest` (64 hex or null), `digest_contract` (§2 or null) | an identity minted by an application; at least one of `id`, `digest`; `digest` requires `digest_contract`. `digest` identifies the native document or revision, `id` the object within it |

Native examples: an OPS frame `{"kind":"native","app":"ops","scheme":"frame","id":"F@L12@Story3","digest":"<model content hash>","digest_contract":"ops-content-hash"}`;
a DEX fact `{"app":"dex","scheme":"fact","id":"B17.width","digest":"<revision manifest sha>","digest_contract":"dex-manifest"}`;
an RPS package `{"app":"rps","scheme":"result-package","id":null,"digest":"<native digest>","digest_contract":"rps-package-v0"}`;
an RPS result set `{"app":"rps","scheme":"result-set","id":"<project slug>/<result set name>","digest":null,"digest_contract":null}`.

References are interpreted within the store's project. Cross-store references are out of scope.

## 5. Relations

| Relation | Class | Reference kinds allowed | Meaning |
|---|---|---|---|
| `input` | causal | record (from `inputs` only) | this record was derived from that record |
| `binding` | causal | record (frozen adapters only) | a frozen type's declared dependency |
| `artifact` | causal | artifact | this record used that file's bytes |
| `corresponds` | navigation | any | a stated correspondence, not a dependency |
| `evidence` | navigation | any | supporting evidence, not a dependency |
| `constituent` | navigation | ifc-element, record, native | a part this record interprets or composes |
| `supersedes` | navigation | record | this record replaces that one; both remain |
| `output` | navigation | artifact, native, record | something this record's process produced |

Rules, all refused when broken:

1. `refs` may not use `input` or `binding`; those come only from `inputs` and adapters.
2. Every `ifc-element` reference used as `constituent` has its `ifc` artefact also present in the
   same record as an `artifact` relation (one entry per distinct IFC file).
3. A record never names something produced from it in a causal relation; producers use `output`.
4. Unknown relation names and reference kinds are refused.

`lineage` follows causal relations only; `dependents` reverses them (the review candidates after a
change — nothing is re-run); navigation is answered by `find` and `show`, which report ambiguity
instead of choosing.

## 6. Core record types

All carry envelope v1 with `producer.app = "cgk"` unless an application asserts a correspondence.

| Type | Payload | refs | inputs |
|---|---|---|---|
| `cgk.project-identity.v1` | `project_id` (UUID string), `name`, `structures` `[{"id", "name"}]` (the initial declaration) | — | `[]` |
| `cgk.designation.v1` | `designation` ∈ `ifc-of-record` · `pinned-component`, `target` (a reference), `basis` (text), `project` (identity sha256) | `target` as `corresponds`; a replaced designation as `supersedes` | `[]` |
| `cgk.correspondence.v1` | `subject`, `object` (references), `assertion` (text), `status` ∈ `asserted` · `withdrawn` · `ambiguous`, `basis` (text) | `subject`, `object` as `corresponds`; evidence as `evidence`; a replaced correspondence as `supersedes` | `[]`; the asserting application is `producer.app` |
| `cgk.snapshot.v1` | `name`, `roots`, `designations` (record references), `closure` (every reference causally reachable from them, verified present) | — | the roots and designations |

No designation or snapshot is "latest" by time. Queries take an explicit designation or snapshot
digest; competing successors are reported, never resolved silently.

### 6.1 Capability declarations

New producers declare their commands as a JSON document (not a store record):

```json
{"schema_version": "cgk.capabilities.v1", "app": "dex", "version": "0.4.0",
 "commands": [{"command": "dex exchange-export", "accepts": [],
               "produces": ["dex.evidence-links.v1"]}]}
```

`cgk next` and `cgk producers` read it beside the existing GEO, SEC, VLA and CAL formats.

## 7. Operations

The CLI mirrors the Python API (`cgk.store`). Every write is a temporary file in the target
directory followed by `os.replace`; nothing partial is ever readable.

| Command | Effect |
|---|---|
| `cgk store init DIR --project-id UUID --name NAME [--structure ID=NAME ...]` | writes the identity record and `project.json`; refuses a non-empty `DIR` |
| `cgk store put DIR FILE` | validates (strict JSON; envelope v1 for new types or a known frozen type; references; relations), writes `exchange/<D5>.json`, prints the digest; identical content returns the existing digest |
| `cgk store put-artifact DIR FILE` | writes `artifacts/<sha256>.<ext>`, prints the digest |
| `cgk store import DIR` | publishes `staging/` (artefacts first, then records), prints `{"published": [...], "existing": [...], "refused": [{"path", "reason"}]}`; exit 0 only when nothing was refused |
| `cgk store get DIR REF.json` | prints the path of the referenced record or artefact after verifying its digest contract |
| `cgk store designate DIR --designation KIND --target REF.json --basis TEXT [--supersedes SHA]` | writes a designation |
| `cgk store index DIR` | rebuilds the query engine as a new generation |
| `cgk find DIR --kind KIND --value VALUE` | records whose `refs` name the value: a GlobalId, a digest, or `app/scheme/id` for natives |
| `cgk lineage DIR SHA`, `cgk dependents DIR SHA` | causal closure and its reverse; artefacts are leaves; missing targets marked |
| `cgk snapshot DIR --name NAME --root SHA ... [--designation SHA ...]` | verifies the closure, writes the snapshot last; refuses an incomplete closure |
| `cgk snapshot verify DIR SHA` | re-verifies every member's digest |

`put` does not require referenced records to be present (records may arrive in any order);
`snapshot` does. Commands that read accept a store directory (detected by `project.json`) or a flat
ADR-0014 exchange directory.

## 8. Index

Disposable and rebuilt from the files. Tables: `records` and `edges(from_sha256, to_sha256,
relation)` as today (ADR-0014 decision 3), plus `refs(from_sha256, relation, kind, key, ref_json)`
with `key` = the sha256 for records and artefacts, the GlobalId for IFC elements, and
`app/scheme/id` or the digest for natives; `artifacts(sha256, path, media)` for stores. Generations
live under `.index/`; a rebuild writes a new generation and switches to it only when complete, so
readers always see a complete previous or new index. SQLite is never a transfer medium between
applications (ADR-0014 decision 5): applications exchange files through these operations.
