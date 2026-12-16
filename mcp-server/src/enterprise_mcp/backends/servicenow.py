"""ServiceNow (ITSM) backends.

MockServiceNow      - SQLite database seeded from data/servicenow_seed.json (persists created incidents)
LiveServiceNow      - real instance via the REST Table API (e.g. a free Personal Developer Instance)
FallbackServiceNow  - tries live first, falls back to mock if the instance is asleep/unreachable
                      (PDIs hibernate when idle - this keeps a demo from breaking)

All return plain dicts with the same keys. Every result carries a "source" field so the agent
(and the audience) can see where the data came from.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from importlib import resources
from typing import Any, Protocol

import httpx

log = logging.getLogger(__name__)

PRIORITY_LABELS = {"1": "1 - Critical", "2": "2 - High", "3": "3 - Moderate", "4": "4 - Low", "5": "5 - Planning"}
OPEN_STATES = ("New", "In Progress", "On Hold")


def priority_from(urgency: int, impact: int) -> str:
    """ServiceNow default priority matrix (urgency x impact, 1 = high)."""
    matrix = {
        (1, 1): "1", (1, 2): "2", (2, 1): "2", (1, 3): "3", (2, 2): "3", (3, 1): "3",
        (2, 3): "4", (3, 2): "4", (3, 3): "5",
    }
    return matrix[(urgency, impact)]


class ServiceNowBackend(Protocol):
    source: str

    async def search_incidents(
        self, application: str | None = None, state: str | None = None, priority: str | None = None,
        open_only: bool = True, limit: int = 20,
    ) -> list[dict[str, Any]]: ...
    async def get_incident(self, number: str) -> dict[str, Any] | None: ...
    async def create_incident(
        self, short_description: str, description: str, application: str | None,
        urgency: int, impact: int, caller: str | None,
    ) -> dict[str, Any]: ...
    async def list_changes(self, application: str | None = None, days_ahead: int = 60) -> list[dict[str, Any]]: ...


# --------------------------------------------------------------------------------------------- mock
class MockServiceNow:
    source = "servicenow-mock"

    def __init__(self, db_path: str = ":memory:", seed: dict[str, Any] | None = None):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(db_path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._init_schema()
        if self._count("incident") == 0:
            self._seed(seed)

    def _count(self, table: str) -> int:
        return self._db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def _init_schema(self) -> None:
        with self._lock:
            self._db.executescript(
                """
                CREATE TABLE IF NOT EXISTS incident (
                  number TEXT PRIMARY KEY, short_description TEXT NOT NULL, description TEXT,
                  cmdb_ci TEXT, priority TEXT, urgency INTEGER, impact INTEGER, state TEXT,
                  assignment_group TEXT, caller TEXT, category TEXT, opened_at TEXT
                );
                CREATE TABLE IF NOT EXISTS change_request (
                  number TEXT PRIMARY KEY, short_description TEXT, cmdb_ci TEXT, type TEXT,
                  state TEXT, risk TEXT, start_date TEXT, assignment_group TEXT
                );
                CREATE INDEX IF NOT EXISTS ix_incident_ci ON incident(cmdb_ci);
                CREATE INDEX IF NOT EXISTS ix_change_ci ON change_request(cmdb_ci);
                """
            )

    def _seed(self, seed: dict[str, Any] | None) -> None:
        if seed is None:
            seed = json.loads(
                resources.files("enterprise_mcp.data").joinpath("servicenow_seed.json").read_text("utf-8")
            )
        now = datetime.now(UTC).replace(microsecond=0)
        with self._lock, self._db:
            for i in seed["incidents"]:
                opened = (now - timedelta(days=i["opened_days_ago"], hours=3)).isoformat()
                self._db.execute(
                    "INSERT INTO incident VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (i["number"], i["short_description"], i.get("description", ""), i["cmdb_ci"], i["priority"],
                     None, None, i["state"], i["assignment_group"], "System", i.get("category"), opened),
                )
            for c in seed["changes"]:
                start = (now + timedelta(days=c["start_in_days"])).replace(hour=20, minute=0, second=0).isoformat()
                self._db.execute(
                    "INSERT INTO change_request VALUES (?,?,?,?,?,?,?,?)",
                    (c["number"], c["short_description"], c["cmdb_ci"], c["type"], c["state"], c["risk"], start,
                     c["assignment_group"]),
                )

    def _incident(self, row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["priority"] = PRIORITY_LABELS.get(d["priority"], d["priority"])
        d["source"] = self.source
        return {k: v for k, v in d.items() if v is not None}

    async def search_incidents(self, application=None, state=None, priority=None, open_only=True, limit=20):
        sql, args = "SELECT * FROM incident WHERE 1=1", []
        if application:
            sql += " AND lower(cmdb_ci) LIKE ?"
            args.append(f"%{application.lower()}%")
        if state:
            sql += " AND lower(state) = ?"
            args.append(state.lower())
        elif open_only:
            sql += f" AND state IN ({','.join('?' * len(OPEN_STATES))})"
            args.extend(OPEN_STATES)
        if priority:
            sql += " AND priority = ?"
            args.append(priority[0])
        sql += " ORDER BY priority ASC, opened_at DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
        return [self._incident(r) for r in rows]

    async def get_incident(self, number: str):
        with self._lock:
            row = self._db.execute("SELECT * FROM incident WHERE upper(number) = ?", (number.upper(),)).fetchone()
        return self._incident(row) if row else None

    async def create_incident(self, short_description, description, application, urgency, impact, caller):
        with self._lock, self._db:
            last = self._db.execute("SELECT max(number) FROM incident").fetchone()[0] or "INC0010000"
            number = f"INC{int(last[3:]) + 1:07d}"
            prio = priority_from(urgency, impact)
            self._db.execute(
                "INSERT INTO incident VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (number, short_description, description, application, prio, urgency, impact, "New",
                 "Service Desk", caller or "AI Agent", "Inquiry",
                 datetime.now(UTC).replace(microsecond=0).isoformat()),
            )
        return await self.get_incident(number)

    async def list_changes(self, application=None, days_ahead=60):
        now = datetime.now(UTC)
        sql, args = "SELECT * FROM change_request WHERE start_date >= ? AND start_date <= ?", [
            now.isoformat(), (now + timedelta(days=days_ahead)).isoformat()]
        if application:
            sql += " AND lower(cmdb_ci) LIKE ?"
            args.append(f"%{application.lower()}%")
        sql += " ORDER BY start_date"
        with self._lock:
            rows = self._db.execute(sql, args).fetchall()
        return [{**dict(r), "source": self.source} for r in rows]


# --------------------------------------------------------------------------------------------- live
class InstanceUnavailable(RuntimeError):
    """Instance is hibernating, unreachable or returned something that isn't the Table API."""


class LiveServiceNow:
    source = "servicenow-live"

    def __init__(self, instance: str, user: str, password: str, timeout: float = 10.0):
        if not (instance and user and password):
            raise ValueError("SERVICENOW_INSTANCE, SERVICENOW_USER and SERVICENOW_PASSWORD are required")
        host = instance.removeprefix("https://").rstrip("/")
        if "." not in host:
            host = f"{host}.service-now.com"
        self._client = httpx.AsyncClient(
            base_url=f"https://{host}/api/now", auth=(user, password), timeout=timeout,
            headers={"Accept": "application/json"}, follow_redirects=False,
        )

    async def _request(self, method: str, path: str, **kw) -> Any:
        try:
            r = await self._client.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise InstanceUnavailable(f"ServiceNow unreachable: {e}") from e
        # A hibernating PDI answers with a redirect / HTML page instead of JSON
        if r.status_code in (301, 302, 303, 307, 503) or "json" not in r.headers.get("content-type", ""):
            raise InstanceUnavailable(f"ServiceNow instance not available (HTTP {r.status_code}, maybe hibernating)")
        r.raise_for_status()
        return r.json()["result"]

    _INC_FIELDS = "number,short_description,description,cmdb_ci,priority,state,assignment_group,caller_id,category,opened_at"

    def _incident(self, r: dict[str, Any]) -> dict[str, Any]:
        return {
            "number": r["number"], "short_description": r["short_description"],
            "description": r.get("description") or None, "cmdb_ci": r.get("cmdb_ci") or None,
            "priority": r.get("priority"), "state": r.get("state"),
            "assignment_group": r.get("assignment_group") or None, "caller": r.get("caller_id") or None,
            "category": r.get("category") or None, "opened_at": r.get("opened_at"), "source": self.source,
        }

    async def search_incidents(self, application=None, state=None, priority=None, open_only=True, limit=20):
        q = []
        if application:
            q.append(f"cmdb_ci.nameLIKE{application}^ORshort_descriptionLIKE{application}")
        if state:
            q.append(f"state={state}")  # display value filter needs sysparm_display_value
        elif open_only:
            q.append("active=true")
        if priority:
            q.append(f"priority={priority[0]}")
        q.append("ORDERBYpriority^ORDERBYDESCopened_at")
        res = await self._request("GET", "/table/incident", params={
            "sysparm_query": "^".join(q), "sysparm_limit": limit, "sysparm_display_value": "true",
            "sysparm_fields": self._INC_FIELDS,
        })
        return [self._incident(r) for r in res]

    async def get_incident(self, number: str):
        res = await self._request("GET", "/table/incident", params={
            "sysparm_query": f"number={number}", "sysparm_limit": 1, "sysparm_display_value": "true",
            "sysparm_fields": self._INC_FIELDS,
        })
        return self._incident(res[0]) if res else None

    async def _ci_sys_id(self, name: str) -> str | None:
        res = await self._request("GET", "/table/cmdb_ci", params={
            "sysparm_query": f"name={name}", "sysparm_limit": 1, "sysparm_fields": "sys_id"})
        return res[0]["sys_id"] if res else None

    async def create_incident(self, short_description, description, application, urgency, impact, caller):
        body: dict[str, Any] = {
            "short_description": short_description,
            "description": description + (f"\n\nAffected application: {application}" if application else "")
            + "\n\n[Created by AI agent via MCP]",
            "urgency": str(urgency), "impact": str(impact),
        }
        if application and (ci := await self._ci_sys_id(application)):
            body["cmdb_ci"] = ci
        res = await self._request("POST", "/table/incident", json=body, params={"sysparm_display_value": "true"})
        return self._incident(res)

    async def list_changes(self, application=None, days_ahead=60):
        q = ["start_date>=javascript:gs.beginningOfToday()",
             f"start_date<=javascript:gs.daysAgoEnd(-{int(days_ahead)})"]
        if application:
            q.append(f"cmdb_ci.nameLIKE{application}")
        q.append("ORDERBYstart_date")
        res = await self._request("GET", "/table/change_request", params={
            "sysparm_query": "^".join(q), "sysparm_display_value": "true", "sysparm_limit": 50,
            "sysparm_fields": "number,short_description,cmdb_ci,type,state,risk,start_date,assignment_group",
        })
        return [{**r, "source": self.source} for r in res]


# ----------------------------------------------------------------------------------------- fallback
class FallbackServiceNow:
    """Live first; on InstanceUnavailable use the mock and say so in the result."""

    def __init__(self, live: LiveServiceNow, mock: MockServiceNow):
        self._live, self._mock = live, mock
        self.source = "servicenow-live+fallback"

    async def _call(self, name: str, *args, **kwargs):
        try:
            return await getattr(self._live, name)(*args, **kwargs)
        except InstanceUnavailable as e:
            log.warning("ServiceNow live call %s failed, using mock: %s", name, e)
            result = await getattr(self._mock, name)(*args, **kwargs)
            note = f"servicenow-mock (fallback: {e})"
            if isinstance(result, list):
                return [{**r, "source": note} for r in result]
            return {**result, "source": note} if result else result

    async def search_incidents(self, *a, **kw):
        return await self._call("search_incidents", *a, **kw)

    async def get_incident(self, *a, **kw):
        return await self._call("get_incident", *a, **kw)

    async def create_incident(self, *a, **kw):
        return await self._call("create_incident", *a, **kw)

    async def list_changes(self, *a, **kw):
        return await self._call("list_changes", *a, **kw)
