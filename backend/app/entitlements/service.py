"""Atomic B2C Quota Governance, Guest/Auth Identity Resolution & Usage Ledger."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import tempfile
import threading
import time
import uuid
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from fastapi import HTTPException, Request, Response

from app.auth.security import _extract_bearer, get_user_by_token
from app.db.database import get_db_path
from app.entitlements.plans import (
    ENTITLEMENT_PLANS,
    EntitlementPlanSpec,
    QuotaResource,
    compute_quota_status,
    get_plan_spec,
)
from app.logging_config import audit_log

GUEST_COOKIE_NAME = "cp_guest_session"
_QUOTA_TX_LOCK = threading.Lock()
_BURST_LOCK = threading.Lock()
_BURST_BUCKETS: dict[str, deque[float]] = {}
_CACHED_GUEST_SECRET: Optional[str] = None


@dataclass(frozen=True)
class EntitlementSubject:
    subject_key: str
    subject_type: str  # "user" | "guest"
    user_id: Optional[str]
    guest_id: Optional[str]
    ip_hash: str


def _get_guest_signing_secret() -> str:
    global _CACHED_GUEST_SECRET
    env_secret = os.environ.get("CODEPILOT_GUEST_SECRET")
    if env_secret:
        return env_secret
    if _CACHED_GUEST_SECRET:
        return _CACHED_GUEST_SECRET

    secret_file = Path(tempfile.gettempdir()) / "codepilot_guest_signing_secret.key"
    try:
        if secret_file.exists():
            val = secret_file.read_text(encoding="utf-8").strip()
            if len(val) >= 32:
                _CACHED_GUEST_SECRET = val
                return val
        generated = secrets.token_hex(32)
        secret_file.write_text(generated, encoding="utf-8")
        _CACHED_GUEST_SECRET = generated
        return generated
    except Exception:
        _CACHED_GUEST_SECRET = secrets.token_hex(32)
        return _CACHED_GUEST_SECRET


def _sign_guest_id(guest_id: str) -> str:
    secret = _get_guest_signing_secret().encode("utf-8")
    sig = hmac.new(secret, guest_id.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{guest_id}.{sig}"


def _verify_guest_cookie(raw_cookie: Optional[str]) -> Optional[str]:
    if not raw_cookie or "." not in raw_cookie:
        return None
    guest_id, provided_sig = raw_cookie.split(".", 1)
    if not guest_id.startswith("gst_") or len(guest_id) < 12:
        return None
    secret = _get_guest_signing_secret().encode("utf-8")
    expected_sig = hmac.new(secret, guest_id.encode("utf-8"), hashlib.sha256).hexdigest()
    if hmac.compare_digest(expected_sig, provided_sig):
        return guest_id
    return None


def _hash_ip(client_ip: str) -> str:
    secret = _get_guest_signing_secret()
    return hashlib.sha256(f"{client_ip}:{secret}".encode("utf-8")).hexdigest()[:16]


def _utc_today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _resets_at_utc_iso() -> str:
    now = datetime.now(timezone.utc)
    nxt = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return nxt.strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def _atomic_quota_conn() -> Iterator[sqlite3.Connection]:
    """Serialize quota mutations with BEGIN IMMEDIATE to eliminate parallel-request race conditions."""
    with _QUOTA_TX_LOCK:
        conn = sqlite3.connect(str(get_db_path()), timeout=15.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.execute("COMMIT")
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
        finally:
            conn.close()


def _ensure_account_row(conn: sqlite3.Connection, subject: EntitlementSubject) -> sqlite3.Row:
    now_iso = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """
        INSERT OR IGNORE INTO entitlement_accounts (subject_key, subject_type, plan, active_items, ip_hash, updated_at)
        VALUES (?, ?, 'free', 0, ?, ?)
        """,
        (subject.subject_key, subject.subject_type, subject.ip_hash, now_iso),
    )
    row = conn.execute(
        "SELECT subject_key, subject_type, plan, active_items, ip_hash, updated_at "
        "FROM entitlement_accounts WHERE subject_key = ?",
        (subject.subject_key,),
    ).fetchone()
    assert row is not None
    return row


def _ensure_daily_row(conn: sqlite3.Connection, subject_key: str, usage_date: str) -> sqlite3.Row:
    conn.execute(
        """
        INSERT OR IGNORE INTO entitlement_daily_usage (subject_key, usage_date, ai_debug_used, executions_used, flowcharts_used)
        VALUES (?, ?, 0, 0, 0)
        """,
        (subject_key, usage_date),
    )
    row = conn.execute(
        "SELECT subject_key, usage_date, ai_debug_used, executions_used, flowcharts_used "
        "FROM entitlement_daily_usage WHERE subject_key = ? AND usage_date = ?",
        (subject_key, usage_date),
    ).fetchone()
    assert row is not None
    return row


def _write_ledger(
    conn: sqlite3.Connection,
    subject_key: str,
    event_type: str,
    resource: str,
    delta: int,
    reason: str = "",
    reference_id: str = "",
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    conn.execute(
        """
        INSERT INTO usage_ledger (id, subject_key, event_type, resource, delta, reason, reference_id, metadata_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            f"ldg_{uuid.uuid4().hex[:12]}",
            subject_key,
            event_type,
            resource,
            delta,
            reason,
            reference_id,
            json.dumps(metadata or {}),
            datetime.now(timezone.utc).isoformat(),
        ),
    )


def resolve_entitlement_subject(request: Request, response: Response) -> EntitlementSubject:
    """Resolve authenticated user_id or signed HttpOnly guest session + IP hash."""
    client_ip = request.client.host if request.client else "unknown"
    ip_hash = _hash_ip(client_ip)

    token = _extract_bearer(request.headers.get("authorization"))
    user = get_user_by_token(token) if token else None
    if user:
        return EntitlementSubject(
            subject_key=f"user:{user.id}",
            subject_type="user",
            user_id=user.id,
            guest_id=None,
            ip_hash=ip_hash,
        )

    guest_id = _verify_guest_cookie(request.cookies.get(GUEST_COOKIE_NAME))
    if not guest_id:
        guest_id = f"gst_{secrets.token_hex(12)}"
        signed = _sign_guest_id(guest_id)
        response.set_cookie(
            key=GUEST_COOKIE_NAME,
            value=signed,
            httponly=True,
            samesite="lax",
            path="/",
            max_age=30 * 24 * 3600,
        )
    return EntitlementSubject(
        subject_key=f"guest:{guest_id}",
        subject_type="guest",
        user_id=None,
        guest_id=guest_id,
        ip_hash=ip_hash,
    )


def subject_for_user(user_id: str, ip_hash: str = "") -> EntitlementSubject:
    return EntitlementSubject(
        subject_key=f"user:{user_id}",
        subject_type="user",
        user_id=user_id,
        guest_id=None,
        ip_hash=ip_hash,
    )


def enforce_burst_limit(subject: EntitlementSubject, plan_spec: Optional[EntitlementPlanSpec] = None) -> None:
    """Enforce per-plan sliding-window burst rate limit (10 req/min Free, 60 req/min Pro)."""
    if os.environ.get("CODEPILOT_ENTITLEMENT_BURST", "1") == "0":
        return

    if plan_spec is None:
        with _atomic_quota_conn() as conn:
            acc = _ensure_account_row(conn, subject)
            plan_spec = get_plan_spec(acc["plan"])

    limit = plan_spec.burst_rpm
    now_m = time.monotonic()
    keys = [subject.subject_key]
    if subject.subject_type == "guest" and subject.ip_hash:
        keys.append(f"guest_ip:{subject.ip_hash}")

    with _BURST_LOCK:
        for k in list(_BURST_BUCKETS.keys()):
            q = _BURST_BUCKETS[k]
            while q and (now_m - q[0]) > 60.0:
                q.popleft()
            if not q:
                _BURST_BUCKETS.pop(k, None)

        for k in keys:
            q = _BURST_BUCKETS.setdefault(k, deque())
            if len(q) >= limit:
                retry_after = max(1, int(60.0 - (now_m - q[0])) + 1)
                raise HTTPException(
                    status_code=429,
                    headers={"Retry-After": str(retry_after)},
                    detail={
                        "error": "BURST_RATE_LIMITED",
                        "plan": plan_spec.plan,
                        "limit_rpm": limit,
                        "retry_after_sec": retry_after,
                        "message": f"Burst rate limit reached ({limit} requests/min on {plan_spec.display_name} tier). Retry in {retry_after}s.",
                    },
                )
        for k in keys:
            _BURST_BUCKETS.setdefault(k, deque()).append(now_m)


def _quota_exceeded_error(
    resource: str,
    plan_spec: EntitlementPlanSpec,
    used: int,
    limit: Optional[int],
    requested: int = 1,
    custom_message: Optional[str] = None,
) -> HTTPException:
    remaining = 0 if limit is None else max(0, limit - used)
    labels = {
        "active_files": "active workspace files",
        "ai_debug_daily": "daily AI debug / auto-correct runs",
        "executions_daily": "daily code executions",
        "flowcharts_daily": "daily visual flowchart generations",
    }
    msg = custom_message or (
        f"{plan_spec.display_name} tier limit reached ({used}/{limit} {labels.get(resource, resource)}). "
        + ("Delete an existing file or upgrade to Pro." if resource == "active_files" else "Upgrade to Pro or wait for the daily UTC reset.")
    )
    return HTTPException(
        status_code=402,
        detail={
            "error": "QUOTA_EXCEEDED",
            "resource": resource,
            "plan": plan_spec.plan,
            "used": used,
            "limit": limit,
            "remaining_slots": remaining,
            "requested": requested,
            "resets_at_utc": _resets_at_utc_iso(),
            "upgrade_required": True,
            "message": msg,
        },
    )


def validate_file_sizes_for_plan(subject: EntitlementSubject, file_sizes: list[tuple[str, int]]) -> EntitlementPlanSpec:
    """Pre-upload validation against plan's max_file_size_bytes (256 KB Free, 5 MB Pro)."""
    with _atomic_quota_conn() as conn:
        acc = _ensure_account_row(conn, subject)
        spec = get_plan_spec(acc["plan"])

    for fname, sz in file_sizes:
        if sz > spec.max_file_size_bytes:
            max_label = "256 KB" if spec.plan == "free" else "5 MB"
            raise HTTPException(
                status_code=413,
                detail={
                    "error": "FILE_SIZE_LIMIT_EXCEEDED",
                    "resource": "max_file_size_bytes",
                    "plan": spec.plan,
                    "filename": fname,
                    "size_bytes": sz,
                    "limit_bytes": spec.max_file_size_bytes,
                    "upgrade_required": spec.plan == "free",
                    "message": f"File '{fname}' ({sz} bytes) exceeds {spec.display_name} tier limit of {max_label} ({spec.max_file_size_bytes} bytes).",
                },
            )
    return spec


def reserve_file_slots(
    subject: EntitlementSubject,
    count: int,
    file_sizes: Optional[list[tuple[str, int]]] = None,
    reason: str = "file_upload",
    metadata: Optional[dict[str, Any]] = None,
) -> EntitlementPlanSpec:
    """Atomically validate file sizes and reserve `count` workspace file slots (all-or-nothing batch preflight)."""
    if file_sizes:
        spec = validate_file_sizes_for_plan(subject, file_sizes)
    else:
        with _atomic_quota_conn() as conn:
            spec = get_plan_spec(_ensure_account_row(conn, subject)["plan"])

    enforce_burst_limit(subject, spec)

    if count <= 0:
        return spec

    now_iso = datetime.now(timezone.utc).isoformat()
    with _atomic_quota_conn() as conn:
        acc = _ensure_account_row(conn, subject)
        spec = get_plan_spec(acc["plan"])
        used = int(acc["active_items"])
        limit = spec.max_active_files

        cur = conn.execute(
            """
            UPDATE entitlement_accounts
            SET active_items = active_items + ?, updated_at = ?
            WHERE subject_key = ? AND (active_items + ?) <= ?
            """,
            (count, now_iso, subject.subject_key, count, limit),
        )
        if cur.rowcount != 1:
            audit_log(
                "quota_exceeded",
                subject_key=subject.subject_key,
                resource="active_files",
                used=used,
                limit=limit,
                requested=count,
            )
            raise _quota_exceeded_error("active_files", spec, used, limit, requested=count)

        _write_ledger(
            conn,
            subject.subject_key,
            event_type="slot_reserve",
            resource="active_files",
            delta=count,
            reason=reason,
            metadata=metadata,
        )
    return spec


def release_file_slots(
    subject: EntitlementSubject,
    count: int,
    reason: str = "file_deleted",
    metadata: Optional[dict[str, Any]] = None,
) -> int:
    """Atomically decrement active_items (floor 0) and log slot release in usage_ledger."""
    if count <= 0:
        return 0
    now_iso = datetime.now(timezone.utc).isoformat()
    with _atomic_quota_conn() as conn:
        acc = _ensure_account_row(conn, subject)
        prev = int(acc["active_items"])
        actual_released = min(prev, count)
        conn.execute(
            """
            UPDATE entitlement_accounts
            SET active_items = MAX(0, active_items - ?), updated_at = ?
            WHERE subject_key = ?
            """,
            (count, now_iso, subject.subject_key),
        )
        _write_ledger(
            conn,
            subject.subject_key,
            event_type="slot_release",
            resource="active_files",
            delta=-actual_released,
            reason=reason,
            metadata=metadata,
        )
    return actual_released


_DAILY_COL: dict[str, str] = {
    "ai_debug_daily": "ai_debug_used",
    "executions_daily": "executions_used",
    "flowcharts_daily": "flowcharts_used",
}


def consume_daily_credit(
    subject: EntitlementSubject,
    resource: QuotaResource,
    amount: int = 1,
    reference_id: str = "",
    reason: str = "",
) -> EntitlementPlanSpec:
    """Atomically enforce burst limit + daily UTC window quota and record in usage_ledger."""
    with _atomic_quota_conn() as conn:
        acc = _ensure_account_row(conn, subject)
        spec = get_plan_spec(acc["plan"])

    enforce_burst_limit(subject, spec)

    col = _DAILY_COL[resource]
    today = _utc_today()
    limit: Optional[int] = getattr(spec, resource)

    with _atomic_quota_conn() as conn:
        acc = _ensure_account_row(conn, subject)
        spec = get_plan_spec(acc["plan"])
        limit = getattr(spec, resource)
        daily = _ensure_daily_row(conn, subject.subject_key, today)
        used = int(daily[col])

        if limit is None:
            conn.execute(
                f"UPDATE entitlement_daily_usage SET {col} = {col} + ? WHERE subject_key = ? AND usage_date = ?",
                (amount, subject.subject_key, today),
            )
        else:
            cur = conn.execute(
                f"UPDATE entitlement_daily_usage SET {col} = {col} + ? "
                f"WHERE subject_key = ? AND usage_date = ? AND ({col} + ?) <= ?",
                (amount, subject.subject_key, today, amount, limit),
            )
            if cur.rowcount != 1:
                audit_log(
                    "quota_exceeded",
                    subject_key=subject.subject_key,
                    resource=resource,
                    used=used,
                    limit=limit,
                    requested=amount,
                )
                raise _quota_exceeded_error(resource, spec, used, limit, requested=amount)

        _write_ledger(
            conn,
            subject.subject_key,
            event_type="credit_consume",
            resource=resource,
            delta=amount,
            reason=reason or resource,
            reference_id=reference_id,
        )
    return spec


def refund_daily_credit(
    subject: EntitlementSubject,
    resource: QuotaResource,
    reference_id: str,
    reason: str,
) -> bool:
    """Idempotently refund 1 daily credit when an infrastructure/AI provider failure occurs."""
    col = _DAILY_COL[resource]
    today = _utc_today()
    with _atomic_quota_conn() as conn:
        if reference_id:
            already = conn.execute(
                "SELECT 1 FROM usage_ledger WHERE subject_key = ? AND event_type = 'credit_refund' AND reference_id = ? AND resource = ?",
                (subject.subject_key, reference_id, resource),
            ).fetchone()
            if already:
                return False
        _ensure_daily_row(conn, subject.subject_key, today)
        conn.execute(
            f"UPDATE entitlement_daily_usage SET {col} = MAX(0, {col} - 1) WHERE subject_key = ? AND usage_date = ?",
            (subject.subject_key, today),
        )
        _write_ledger(
            conn,
            subject.subject_key,
            event_type="credit_refund",
            resource=resource,
            delta=-1,
            reason=reason,
            reference_id=reference_id,
        )
    return True


def set_subject_plan(subject: EntitlementSubject, plan: str) -> dict[str, Any]:
    spec = get_plan_spec(plan)
    now_iso = datetime.now(timezone.utc).isoformat()
    with _atomic_quota_conn() as conn:
        _ensure_account_row(conn, subject)
        conn.execute(
            "UPDATE entitlement_accounts SET plan = ?, updated_at = ? WHERE subject_key = ?",
            (spec.plan, now_iso, subject.subject_key),
        )
        _write_ledger(
            conn,
            subject.subject_key,
            event_type="plan_upgrade",
            resource="plan",
            delta=0,
            reason=f"switched_to_{spec.plan}",
        )
    return get_entitlements_snapshot(subject)


def get_entitlements_snapshot(subject: EntitlementSubject) -> dict[str, Any]:
    today = _utc_today()
    with _atomic_quota_conn() as conn:
        acc = _ensure_account_row(conn, subject)
        daily = _ensure_daily_row(conn, subject.subject_key, today)

    spec = get_plan_spec(acc["plan"])

    def _metric(used: int, limit: Optional[int]) -> dict[str, Any]:
        return {
            "used": used,
            "limit": limit,
            "remaining": None if limit is None else max(0, limit - used),
            "status": compute_quota_status(used, limit),
        }

    return {
        "plan": spec.plan,
        "subject_type": subject.subject_type,
        "resets_at_utc": _resets_at_utc_iso(),
        "limits": {
            "max_active_files": spec.max_active_files,
            "max_file_size_bytes": spec.max_file_size_bytes,
            "ai_debug_daily": spec.ai_debug_daily,
            "executions_daily": spec.executions_daily,
            "flowcharts_daily": spec.flowcharts_daily,
            "burst_rpm": spec.burst_rpm,
        },
        "quotas": {
            "active_files": _metric(int(acc["active_items"]), spec.max_active_files),
            "ai_debug_daily": _metric(int(daily["ai_debug_used"]), spec.ai_debug_daily),
            "executions_daily": _metric(int(daily["executions_used"]), spec.executions_daily),
            "flowcharts_daily": _metric(int(daily["flowcharts_used"]), spec.flowcharts_daily),
        },
    }


def list_workspace_items(subject: EntitlementSubject) -> list[dict[str, Any]]:
    with _atomic_quota_conn() as conn:
        rows = conn.execute(
            "SELECT id, filename, language_id, size_bytes, content, created_at "
            "FROM workspace_items WHERE subject_key = ? ORDER BY created_at ASC",
            (subject.subject_key,),
        ).fetchall()
    return [dict(r) for r in rows]


def save_workspace_items_atomic(
    subject: EntitlementSubject,
    items: list[dict[str, str]],
) -> tuple[list[dict[str, Any]], EntitlementPlanSpec]:
    """Batch-preflight and atomically insert new workspace items (or overwrite existing filenames without extra slot)."""
    file_sizes = [(it["filename"], len(it["content"].encode("utf-8"))) for it in items]
    spec = validate_file_sizes_for_plan(subject, file_sizes)
    enforce_burst_limit(subject, spec)

    now_iso = datetime.now(timezone.utc).isoformat()
    saved: list[dict[str, Any]] = []

    with _atomic_quota_conn() as conn:
        acc = _ensure_account_row(conn, subject)
        spec = get_plan_spec(acc["plan"])
        existing_rows = conn.execute(
            "SELECT id, filename FROM workspace_items WHERE subject_key = ?",
            (subject.subject_key,),
        ).fetchall()
        existing_by_name = {r["filename"]: r["id"] for r in existing_rows}

        # Deduplicate batch filenames (last write wins) before counting new slots
        deduped: dict[str, dict[str, str]] = {}
        for it in items:
            deduped[it["filename"]] = it

        new_slots_needed = sum(1 for fname in deduped if fname not in existing_by_name)
        used = int(acc["active_items"])
        limit = spec.max_active_files

        if new_slots_needed > 0:
            cur = conn.execute(
                """
                UPDATE entitlement_accounts
                SET active_items = active_items + ?, updated_at = ?
                WHERE subject_key = ? AND (active_items + ?) <= ?
                """,
                (new_slots_needed, now_iso, subject.subject_key, new_slots_needed, limit),
            )
            if cur.rowcount != 1:
                audit_log(
                    "quota_exceeded",
                    subject_key=subject.subject_key,
                    resource="active_files",
                    used=used,
                    limit=limit,
                    requested=new_slots_needed,
                )
                raise _quota_exceeded_error("active_files", spec, used, limit, requested=new_slots_needed)

            _write_ledger(
                conn,
                subject.subject_key,
                event_type="slot_reserve",
                resource="active_files",
                delta=new_slots_needed,
                reason="workspace_upload",
                metadata={"filenames": list(deduped.keys())},
            )

        for fname, it in deduped.items():
            sz = len(it["content"].encode("utf-8"))
            lang = it.get("language_id", "python")
            if fname in existing_by_name:
                item_id = existing_by_name[fname]
                conn.execute(
                    "UPDATE workspace_items SET language_id = ?, size_bytes = ?, content = ? WHERE id = ?",
                    (lang, sz, it["content"], item_id),
                )
            else:
                item_id = f"wi_{uuid.uuid4().hex[:10]}"
                conn.execute(
                    """
                    INSERT INTO workspace_items (id, subject_key, filename, language_id, size_bytes, content, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (item_id, subject.subject_key, fname, lang, sz, it["content"], now_iso),
                )
            saved.append(
                {
                    "id": item_id,
                    "filename": fname,
                    "language_id": lang,
                    "size_bytes": sz,
                    "created_at": now_iso,
                }
            )

    return saved, spec


def delete_workspace_item_atomic(subject: EntitlementSubject, item_id: str) -> bool:
    """Atomically delete workspace item owned by subject and release 1 slot."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with _atomic_quota_conn() as conn:
        _ensure_account_row(conn, subject)
        cur = conn.execute(
            "DELETE FROM workspace_items WHERE id = ? AND subject_key = ?",
            (item_id, subject.subject_key),
        )
        if cur.rowcount != 1:
            return False
        conn.execute(
            "UPDATE entitlement_accounts SET active_items = MAX(0, active_items - 1), updated_at = ? WHERE subject_key = ?",
            (now_iso, subject.subject_key),
        )
        _write_ledger(
            conn,
            subject.subject_key,
            event_type="slot_release",
            resource="active_files",
            delta=-1,
            reason="workspace_file_deleted",
            reference_id=item_id,
        )
    return True
