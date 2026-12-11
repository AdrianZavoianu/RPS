"""SAS suite channel client (SAS ARCHITECTURE.md, "Suite channel"); no Qt imports.

Every request carries a keyed MAC and every reply must carry a MAC over our nonce
and its body. A reply that does not verify is not SAS: the caller treats SAS as
unavailable. The key stays in this process; it never enters a header.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
import secrets
import threading
import urllib.error
import urllib.request

from rps_sas_launch import _constant, _pairs, read_json, validate_contract

TIMEOUT = 3.0
# SAS answers an activation after it has focused a Windows window or started an app.
ACTIVATE_TIMEOUT = 12.0
UNAVAILABLE = "SAS unavailable"


class HubUnavailable(Exception):
    """SAS is absent, refused, or answered without a verifiable reply."""


def hub_mac(key: str, *fields) -> str:
    message = "\n".join(str(field) for field in fields).encode()
    return hmac.new(bytes.fromhex(key), message, hashlib.sha256).hexdigest()


def body_sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


class HubClient:
    """One instance's channel; safe to call from worker threads."""

    def __init__(self, sidecar: Path, instance_id: str, project_id: str):
        self.sidecar = Path(sidecar)
        self.instance_id = instance_id
        self.project_id = project_id
        self._credential: dict | None = None
        self._lock = threading.Lock()
        # Loopback only: an environment proxy must never see these requests.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _read_credential(self) -> dict:
        try:
            credential = read_json(self.sidecar)
            validate_contract(credential, "sas.hub-credential.v1")
        except (OSError, ValueError) as error:
            raise HubUnavailable(f"{UNAVAILABLE}: no usable hub credential") from error
        if credential["instance_id"] != self.instance_id:
            raise HubUnavailable(f"{UNAVAILABLE}: hub credential belongs to another instance")
        return credential

    def _call(self, method: str, path: str, body: bytes = b"") -> object:
        with self._lock:
            if self._credential is None:
                self._credential = self._read_credential()
            credential = self._credential
        for attempt in range(2):
            nonce = secrets.token_hex(16)
            ids = (credential["instance_id"], credential["generation"])
            mac = hub_mac(
                credential["key"], "sas-hub-request", *ids, method, path, nonce, body_sha256(body)
            )
            headers = {
                "SAS-Hub-Instance": ids[0],
                "SAS-Hub-Generation": ids[1],
                "SAS-Hub-Nonce": nonce,
                "SAS-Hub-MAC": mac,
            }
            if body:
                headers["Content-Type"] = "application/json"
            request = urllib.request.Request(
                credential["endpoint"].rstrip("/") + path,
                data=body or None,
                method=method,
                headers=headers,
            )
            try:
                timeout = TIMEOUT if method == "GET" else ACTIVATE_TIMEOUT
                with self._opener.open(request, timeout=timeout) as response:
                    status, reply = response.status, response.read()
                    signature = response.headers.get("SAS-Hub-MAC")
            except urllib.error.HTTPError as error:
                status, reply = error.code, error.read()
                signature = error.headers.get("SAS-Hub-MAC")
            except (urllib.error.URLError, OSError) as error:
                raise HubUnavailable(f"{UNAVAILABLE}: {error}") from error
            if status == 401:
                # A restarted SAS signs with a new key; a 401 is never trusted, signed or not.
                if attempt == 1:
                    break
                with self._lock:
                    self._credential = credential = self._read_credential()
                continue
            expected = hub_mac(
                credential["key"], "sas-hub-reply", *ids, nonce, status, body_sha256(reply)
            )
            if not isinstance(signature, str) or not hmac.compare_digest(signature, expected):
                raise HubUnavailable(f"{UNAVAILABLE}: reply failed verification")
            if status != 200:
                raise HubUnavailable(f"{UNAVAILABLE}: SAS answered {status}")
            try:
                return json.loads(reply, object_pairs_hook=_pairs, parse_constant=_constant)
            except ValueError as error:
                raise HubUnavailable(f"{UNAVAILABLE}: unreadable reply") from error
        raise HubUnavailable(f"{UNAVAILABLE}: credential refused after reread")

    def members(self) -> dict:
        members = self._call("GET", "/hub/v1/members")
        try:
            validate_contract(members, "sas.hub-members.v1")
        except ValueError as error:
            raise HubUnavailable(f"{UNAVAILABLE}: invalid member list") from error
        if members["project_id"] != self.project_id:
            raise HubUnavailable(f"{UNAVAILABLE}: member list names another project")
        return members

    def activate(self, member_id: str, roster_revision: int, command_id: str) -> dict:
        body = json.dumps(
            {"member_id": member_id, "roster_revision": roster_revision, "command_id": command_id},
            separators=(",", ":"),
        ).encode()
        activation = self._call("POST", "/hub/v1/activate", body)
        try:
            validate_contract(activation, "sas.hub-activation.v1")
            if (activation["outcome"] == "url") != (activation["url"] is not None):
                raise ValueError("only a url outcome carries a URL")
        except ValueError as error:
            raise HubUnavailable(f"{UNAVAILABLE}: invalid activation reply") from error
        if activation["command_id"] != command_id:
            raise HubUnavailable(f"{UNAVAILABLE}: activation answers another command")
        return activation
