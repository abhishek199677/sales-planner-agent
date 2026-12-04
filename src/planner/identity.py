"""Mock Microsoft Entra ID: directory of users and signed bearer tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field

TOKEN_VERSION = "1"


class TokenError(Exception):
    pass


@dataclass(frozen=True)
class Identity:
    user_id: str
    upn: str
    tenant_id: str
    department: str
    roles: frozenset[str] = field(default_factory=frozenset)
    groups: frozenset[str] = field(default_factory=frozenset)
    regions: frozenset[str] = field(default_factory=frozenset)
    can_edit: bool = False

    @property
    def claims(self) -> dict[str, tuple[object, ...]]:
        return {
            "regions": tuple(sorted(self.regions)),
            "roles": tuple(sorted(self.roles)),
            "groups": tuple(sorted(self.groups)),
        }

    def has_role(self, role: str) -> bool:
        return role in self.roles or "admin" in self.roles


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class Directory:
    def __init__(self, tenant_id: str, secret: str):
        self.tenant_id = tenant_id
        self._secret = secret.encode("utf-8")
        self._users: dict[str, Identity] = {}

    def register(self, identity: Identity) -> None:
        self._users[identity.user_id] = identity

    def lookup(self, user_id: str) -> Identity:
        try:
            return self._users[user_id]
        except KeyError as exc:
            raise TokenError(f"unknown user {user_id!r}") from exc

    def issue(self, user_id: str, ttl_seconds: int = 3600, now: float | None = None) -> str:
        identity = self.lookup(user_id)
        issued_at = int(now if now is not None else time.time())
        payload = {
            "v": TOKEN_VERSION,
            "sub": identity.user_id,
            "upn": identity.upn,
            "tid": identity.tenant_id,
            "exp": issued_at + ttl_seconds,
            "iat": issued_at,
        }
        body = _b64e(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode())
        return f"{body}.{self._sign(body)}"

    def verify(self, token: str, now: float | None = None) -> Identity:
        if not token or token.count(".") != 1:
            raise TokenError("malformed token")
        body, signature = token.split(".")
        if not hmac.compare_digest(self._sign(body), signature):
            raise TokenError("signature mismatch")

        try:
            payload = json.loads(_b64d(body))
        except (ValueError, json.JSONDecodeError) as exc:
            raise TokenError("undecodable payload") from exc

        if payload.get("v") != TOKEN_VERSION:
            raise TokenError("unsupported token version")
        if payload.get("tid") != self.tenant_id:
            raise TokenError("tenant mismatch")

        current = int(now if now is not None else time.time())
        if int(payload.get("exp", 0)) < current:
            raise TokenError("token expired")

        identity = self.lookup(payload["sub"])
        if identity.tenant_id != payload["tid"]:
            raise TokenError("subject tenant mismatch")
        return identity

    def _sign(self, body: str) -> str:
        digest = hmac.new(self._secret, body.encode("ascii"), hashlib.sha256).digest()
        return _b64e(digest)


def default_directory() -> Directory:
    directory = Directory(
        tenant_id="simpligence.onmicrosoft.com",
        secret="local-dev-secret-do-not-use-in-production",
    )
    tenants = directory.tenant_id
    for identity in [
        Identity(
            user_id="sales.andhra",
            upn="sales.andhra@simpligence.com",
            tenant_id=tenants,
            department="Sales",
            roles=frozenset({"sales_agent"}),
            groups=frozenset({"sg-ap-sales"}),
            regions=frozenset({"AP-AND"}),
        ),
        Identity(
            user_id="sales.south",
            upn="sales.south@simpligence.com",
            tenant_id=tenants,
            department="Sales",
            roles=frozenset({"sales_agent"}),
            groups=frozenset({"sg-south-sales"}),
            regions=frozenset({"AP-AND", "TS-TEL", "TN-TAM"}),
        ),
        Identity(
            user_id="warehouse.ops",
            upn="warehouse.ops@simpligence.com",
            tenant_id=tenants,
            department="Operations",
            roles=frozenset({"warehouse_ops"}),
            groups=frozenset({"sg-warehouse"}),
            regions=frozenset({"AP-AND"}),
        ),
        Identity(
            user_id="finance.ap",
            upn="finance.ap@simpligence.com",
            tenant_id=tenants,
            department="Finance",
            roles=frozenset({"finance"}),
            groups=frozenset({"sg-finance"}),
            regions=frozenset({"AP-AND"}),
            can_edit=True,
        ),
        Identity(
            user_id="engineer.platform",
            upn="engineer.platform@simpligence.com",
            tenant_id=tenants,
            department="Engineering",
            roles=frozenset({"engineer"}),
            groups=frozenset({"sg-platform"}),
            regions=frozenset(),
        ),
        Identity(
            user_id="sales.international",
            upn="sales.international@simpligence.com",
            tenant_id=tenants,
            department="Sales",
            roles=frozenset({"sales_agent"}),
            groups=frozenset({"sg-intl-sales"}),
            regions=frozenset(),
        ),
        Identity(
            user_id="admin.global",
            upn="admin.global@simpligence.com",
            tenant_id=tenants,
            department="IT",
            roles=frozenset({"admin", "sales_agent"}),
            groups=frozenset({"sg-all"}),
            regions=frozenset({"AP-AND", "TS-TEL", "TN-TAM"}),
            can_edit=True,
        ),
    ]:
        directory.register(identity)
    return directory
