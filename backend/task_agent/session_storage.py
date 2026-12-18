"""Signed S1 ledger and per-session keys owned by the desktop account."""
from __future__ import annotations

import os
import secrets
import sqlite3
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from threading import RLock
from typing import Literal

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from vv_agent.session.content_store import (
    ContentBindingMismatch, KeyDestroyOutcome, KeyDestroyStatus, KeyUnavailable, WrappedDataKey,
)
from vv_agent.session.content_runtime import bind_content_key_provider
from vv_agent.session.ledger import Ed25519LedgerSigner
from vv_agent.session.sqlite import SQLiteStore
from vv_agent.session.store import ClaimedWork, WorkCursor

LEDGER_NAME = "sessions-s1.db"


class UnsupportedSessionStore(ValueError):
    pass


def _protect(value: bytes) -> bytes:
    if os.name == "nt":
        import win32crypt
        return win32crypt.CryptProtectData(value, "VectorVein", None, None, None, 1)
    return value


def _unprotect(value: bytes) -> bytes:
    if os.name == "nt":
        import win32crypt
        return win32crypt.CryptUnprotectData(value, None, None, None, 1)[1]
    return value


class DesktopKeys:
    """Keep one independently erasable wrapping key per session outside the ledger."""

    provider_id = "vectorvein-desktop-v1"

    def __init__(self, path: Path):
        self.lock = RLock()
        self.db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, check_same_thread=False)
        self.db.execute("PRAGMA secure_delete=ON")

    def close(self):
        self.db.close()

    @contextmanager
    def connect(self):
        with self.lock, self.db:
            yield self.db

    def signer(self) -> Ed25519LedgerSigner:
        with self.connect() as db:
            row = db.execute("SELECT private_key FROM signing WHERE id=1").fetchone()
        if row is None:
            raise KeyUnavailable("Missing desktop ledger signing key")
        key = Ed25519PrivateKey.from_private_bytes(_unprotect(row[0]))
        return Ed25519LedgerSigner("desktop-v1", key)

    def generate_data_key(self, tenant_id: str, session_id: str) -> WrappedDataKey:
        key_id = secrets.token_hex(32)
        wrapping = AESGCM.generate_key(bit_length=256)
        nonce = secrets.token_bytes(12)
        encrypted = AESGCM(wrapping).encrypt(nonce, secrets.token_bytes(32), key_id.encode())
        with self.connect() as db:
            db.execute("INSERT INTO keys VALUES(?,?,?,?,NULL)", (key_id, tenant_id, session_id, _protect(wrapping)))
        return WrappedDataKey(tenant_id, session_id, key_id, nonce + encrypted)

    def unwrap(self, tenant_id: str, session_id: str, wrapped_key: WrappedDataKey) -> bytes:
        if (wrapped_key.tenant_id, wrapped_key.session_id) != (tenant_id, session_id):
            raise ContentBindingMismatch("Invalid desktop session key owner")
        with self.connect() as db:
            row = db.execute("SELECT secret FROM keys WHERE id=? AND tenant=? AND session=?",
                             (wrapped_key.key_id, tenant_id, session_id)).fetchone()
        if row is None or row[0] is None:
            raise KeyUnavailable("Missing desktop session key")
        blob = wrapped_key.wrapped_key
        return AESGCM(_unprotect(row[0])).decrypt(blob[:12], blob[12:], wrapped_key.key_id.encode())

    def destroy(self, tenant_id: str, key_id: str) -> KeyDestroyOutcome:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT evidence FROM keys WHERE id=? AND tenant=?", (key_id, tenant_id)).fetchone()
            if row is None:
                return KeyDestroyOutcome(False, KeyDestroyStatus.KEY_UNAVAILABLE, None, "Unknown desktop key")
            if row[0] is not None:
                return KeyDestroyOutcome(True, KeyDestroyStatus.ALREADY_DESTROYED, row[0])
            evidence = secrets.token_hex(32)
            db.execute("UPDATE keys SET secret=NULL,evidence=? WHERE id=?", (evidence, key_id))
        return KeyDestroyOutcome(True, KeyDestroyStatus.DESTROYED, evidence)


class DesktopSessionStore(SQLiteStore):
    """Round-robin the local worker's single drive slot across runnable sessions."""

    _last_drive: WorkCursor | None = None

    def drive_store_factory(self):
        def open_store():
            connection = DesktopSessionStore.standalone(
                self.path, clock=self.clock, busy_timeout_ms=self.busy_timeout_ms,
                heartbeat_busy_timeout_ms=self.heartbeat_busy_timeout_ms,
            )
            return self._inherit_runtime_configuration(connection)

        return open_store

    def claim_runnable(
        self, *, owner: str, ttl_ms: int, limit: int = 100, after: WorkCursor | None = None,
        work_kinds: tuple[Literal["drive", "project"], ...] | None = None,
        projection_consumers: tuple[str, ...] | None = None,
    ) -> tuple[ClaimedWork, ...]:
        # The coordinator starts each tick at the first ID. A parked parent with
        # a pending child result can then starve its remaining children.
        cursor = after or self._last_drive
        page = super().claim_runnable(owner=owner, ttl_ms=ttl_ms, limit=limit, after=cursor,
                                      work_kinds=work_kinds, projection_consumers=projection_consumers)
        if not page and after is None and cursor is not None:
            page = super().claim_runnable(owner=owner, ttl_ms=ttl_ms, limit=limit,
                                          work_kinds=work_kinds, projection_consumers=projection_consumers)
        for claim in page:
            if claim.work.kind == "drive":
                self._last_drive = claim.work.cursor
        return page


@contextmanager
def open_session_store(task_root: Path, *, create: bool = False):
    ledger = task_root / LEDGER_NAME
    key_dir = task_root / "session-keys"
    key_path = key_dir / "keys.db"
    if create:
        key_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not ledger.exists():
            with closing(sqlite3.connect(key_path)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE IF NOT EXISTS signing(id INTEGER PRIMARY KEY, private_key BLOB NOT NULL)")
                db.execute("""CREATE TABLE IF NOT EXISTS keys(id TEXT PRIMARY KEY, tenant TEXT NOT NULL,
                              session TEXT NOT NULL, secret BLOB, evidence TEXT)""")
                if not db.execute("SELECT 1 FROM signing").fetchone():
                    db.execute("INSERT INTO signing VALUES(1,?)", (_protect(secrets.token_bytes(32)),))
    elif not ledger.is_file():
        raise FileNotFoundError("Missing desktop session ledger")
    if not key_path.is_file():
        raise KeyUnavailable("Missing desktop session key store")
    with closing(DesktopKeys(key_path)) as keys, ExitStack() as stack:
        try:
            # A sibling can hold the SQLite writer for longer than the SDK's 250 ms
            # heartbeat timeout during delegation. Use the normal writer wait within the 60 s lease.
            store = stack.enter_context(DesktopSessionStore.standalone(str(ledger), heartbeat_busy_timeout_ms=5000))
        except ValueError as error:
            raise UnsupportedSessionStore("Incompatible desktop session ledger") from error
        signer = keys.signer()
        store.configure_input_admission(signer)
        bind_content_key_provider(store, keys)
        if create:
            store.install_schema()
            store.enable_w3_writes()
        store.configure_reader(level=3)
        yield store


def audit_session(task_root: Path, task_id: str) -> dict:
    """Export the verified S1 prefix without hydrating prompts or tool results."""
    from vv_agent.session.audit import make_audit_envelope, verify_audit_chain

    with open_session_store(task_root) as sdk:
        sdk.connection.execute("BEGIN")
        head, digest = sdk.verify_ledger(task_id)
        _, records, _ = sdk.read_state(task_id, expected_head=(head, digest))
        chains = sdk.connection.execute(
            "SELECT chain_digest FROM sk_record WHERE tenant_id=? AND session_id=? ORDER BY seq",
            (sdk.tenant_id, task_id),
        )
        envelopes = [make_audit_envelope(sdk.tenant_id, row, chain)
                     for row, (chain,) in zip(records, chains, strict=True)]
        verify_audit_chain(envelopes)
        return {"session_id": task_id, "head": head, "chain_digest": digest, "records": envelopes}
