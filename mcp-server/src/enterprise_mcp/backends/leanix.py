"""SAP LeanIX (Enterprise Architecture Management) backends.

MockLeanIX  - reads demo fact sheets from data/leanix_factsheets.json
LiveLeanIX  - talks to a real LeanIX workspace via the Pathfinder GraphQL API
              (auth: API token from Administration > Technical Users -> OAuth2 client_credentials)

Both return plain dicts with the same shape, so the MCP tools don't care which one is active.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from importlib import resources
from typing import Any, Protocol

import httpx


def eol_status(end_of_life: str | None, today: date | None = None, warn_days: int = 365) -> str:
    """Classify an end-of-life date: 'unknown', 'supported', 'eol_soon' (within warn_days) or 'eol'."""
    if not end_of_life:
        return "unknown"
    today = today or datetime.now(UTC).date()
    eol = date.fromisoformat(end_of_life)
    if eol < today:
        return "eol"
    if eol <= today + timedelta(days=warn_days):
        return "eol_soon"
    return "supported"


class LeanIXBackend(Protocol):
    source: str

    async def search_applications(self, query: str = "", lifecycle: str | None = None) -> list[dict[str, Any]]: ...
    async def get_application(self, name_or_id: str) -> dict[str, Any] | None: ...
    async def find_eol_components(self, within_days: int = 365) -> list[dict[str, Any]]: ...


# --------------------------------------------------------------------------------------------- mock
class MockLeanIX:
    source = "leanix-mock"

    def __init__(self, data: dict[str, Any] | None = None, today: date | None = None):
        if data is None:
            raw = resources.files("enterprise_mcp.data").joinpath("leanix_factsheets.json").read_text("utf-8")
            data = json.loads(raw)
        self._today = today
        self._components = {c["id"]: c for c in data["itComponents"]}
        self._apps = {a["id"]: a for a in data["applications"]}

    def _summary(self, app: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": app["id"],
            "name": app["name"],
            "alias": app.get("alias"),
            "lifecycle": app["lifecycle"],
            "businessCriticality": app["businessCriticality"],
            "owner": app["owner"],
        }

    def _find(self, name_or_id: str) -> dict[str, Any] | None:
        key = name_or_id.strip().lower()
        for app in self._apps.values():
            if key in (app["id"].lower(), app["name"].lower(), (app.get("alias") or "").lower()):
                return app
        # fuzzy fallback: substring match on name
        matches = [a for a in self._apps.values() if key and key in a["name"].lower()]
        return matches[0] if len(matches) == 1 else None

    async def search_applications(self, query: str = "", lifecycle: str | None = None) -> list[dict[str, Any]]:
        q = query.strip().lower()
        result = []
        for app in self._apps.values():
            haystack = " ".join(
                [app["name"], app.get("alias") or "", app["description"], " ".join(app["businessCapabilities"])]
            ).lower()
            if q and q not in haystack:
                continue
            if lifecycle and app["lifecycle"].lower() != lifecycle.lower():
                continue
            result.append(self._summary(app))
        return result

    async def get_application(self, name_or_id: str) -> dict[str, Any] | None:
        app = self._find(name_or_id)
        if not app:
            return None
        components = []
        for cid in app["itComponents"]:
            c = self._components[cid]
            components.append({**c, "eolStatus": eol_status(c["endOfLife"], self._today)})
        return {
            **app,
            "itComponents": components,
            "interfacesTo": [self._apps[i]["name"] for i in app["interfacesTo"]],
            "successor": self._apps[app["successor"]]["name"] if app.get("successor") else None,
            "source": self.source,
        }

    async def find_eol_components(self, within_days: int = 365) -> list[dict[str, Any]]:
        out = []
        for c in self._components.values():
            status = eol_status(c["endOfLife"], self._today, warn_days=within_days)
            if status not in ("eol", "eol_soon"):
                continue
            used_by = [a["name"] for a in self._apps.values() if c["id"] in a["itComponents"]]
            out.append({**c, "eolStatus": status, "usedByApplications": used_by})
        return sorted(out, key=lambda c: c["endOfLife"])


# --------------------------------------------------------------------------------------------- live
_APP_FIELDS = """
  id name displayName description
  ... on Application {
    alias
    lifecycle { asString phases { phase startDate } }
    businessCriticality
    functionalSuitability
    technicalSuitability
    subscriptions { edges { node { user { displayName } type } } }
    relApplicationToITComponent { edges { node { factSheet { id name
      ... on ITComponent { lifecycle { phases { phase startDate } } }
    } } } }
    relApplicationToApplication: relProviderApplicationToInterface { edges { node { factSheet { name } } } }
    relApplicationToBusinessCapability { edges { node { factSheet { name } } } }
  }
"""


class LiveLeanIX:
    """Minimal LeanIX GraphQL client. Field names follow the default LeanIX meta model;
    adjust _APP_FIELDS if your workspace uses a customised data model."""

    source = "leanix-live"

    def __init__(self, host: str, api_token: str, timeout: float = 15.0):
        if not host or not api_token:
            raise ValueError("LEANIX_HOST and LEANIX_API_TOKEN are required for live mode")
        self._base = f"https://{host}"
        self._api_token = api_token
        self._client = httpx.AsyncClient(timeout=timeout)
        self._access_token: str | None = None

    async def _token(self) -> str:
        if self._access_token is None:
            r = await self._client.post(
                f"{self._base}/services/mtm/v1/oauth2/token",
                auth=("apitoken", self._api_token),
                data={"grant_type": "client_credentials"},
            )
            r.raise_for_status()
            self._access_token = r.json()["access_token"]
        return self._access_token

    async def _gql(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        r = await self._client.post(
            f"{self._base}/services/pathfinder/v1/graphql",
            headers={"Authorization": f"Bearer {await self._token()}"},
            json={"query": query, "variables": variables or {}},
        )
        r.raise_for_status()
        body = r.json()
        if body.get("errors"):
            raise RuntimeError(f"LeanIX GraphQL error: {body['errors']}")
        return body["data"]

    @staticmethod
    def _phase_date(lifecycle: dict | None, phase: str) -> str | None:
        for p in (lifecycle or {}).get("phases") or []:
            if p["phase"] == phase:
                return p["startDate"]
        return None

    def _map_app(self, n: dict[str, Any]) -> dict[str, Any]:
        comps = []
        for e in (n.get("relApplicationToITComponent") or {}).get("edges", []):
            fs = e["node"]["factSheet"]
            eol = self._phase_date(fs.get("lifecycle"), "endOfLife")
            comps.append({"id": fs["id"], "name": fs["name"], "endOfLife": eol, "eolStatus": eol_status(eol)})
        owners = [
            e["node"]["user"]["displayName"]
            for e in (n.get("subscriptions") or {}).get("edges", [])
            if e["node"].get("type") == "RESPONSIBLE"
        ]
        return {
            "id": n["id"],
            "name": n["name"],
            "alias": n.get("alias"),
            "description": n.get("description"),
            "lifecycle": (n.get("lifecycle") or {}).get("asString"),
            "businessCriticality": n.get("businessCriticality"),
            "functionalFit": n.get("functionalSuitability"),
            "technicalFit": n.get("technicalSuitability"),
            "owner": ", ".join(owners) or None,
            "businessCapabilities": [
                e["node"]["factSheet"]["name"]
                for e in (n.get("relApplicationToBusinessCapability") or {}).get("edges", [])
            ],
            "itComponents": comps,
            "interfacesTo": [
                e["node"]["factSheet"]["name"]
                for e in (n.get("relApplicationToApplication") or {}).get("edges", [])
            ],
            "source": self.source,
        }

    async def search_applications(self, query: str = "", lifecycle: str | None = None) -> list[dict[str, Any]]:
        q = (
            "query($q: String) { allFactSheets(factSheetType: Application, filter: {fullTextSearch: $q}, first: 50)"
            f" {{ edges {{ node {{ {_APP_FIELDS} }} }} }} }}"
        )
        data = await self._gql(q, {"q": query or None})
        apps = [self._map_app(e["node"]) for e in data["allFactSheets"]["edges"]]
        if lifecycle:
            apps = [a for a in apps if (a["lifecycle"] or "").lower() == lifecycle.lower()]
        return [
            {k: a[k] for k in ("id", "name", "alias", "lifecycle", "businessCriticality", "owner")} for a in apps
        ]

    async def get_application(self, name_or_id: str) -> dict[str, Any] | None:
        q = (
            "query($q: String) { allFactSheets(factSheetType: Application, filter: {fullTextSearch: $q}, first: 5)"
            f" {{ edges {{ node {{ {_APP_FIELDS} }} }} }} }}"
        )
        data = await self._gql(q, {"q": name_or_id})
        edges = data["allFactSheets"]["edges"]
        if not edges:
            return None
        exact = [e for e in edges if e["node"]["name"].lower() == name_or_id.lower()]
        return self._map_app((exact or edges)[0]["node"])

    async def find_eol_components(self, within_days: int = 365) -> list[dict[str, Any]]:
        q = """query { allFactSheets(factSheetType: ITComponent, first: 500) { edges { node {
              id name ... on ITComponent {
                lifecycle { phases { phase startDate } }
                relITComponentToApplication { edges { node { factSheet { name } } } }
              } } } } }"""
        data = await self._gql(q)
        out = []
        for e in data["allFactSheets"]["edges"]:
            n = e["node"]
            eol = self._phase_date(n.get("lifecycle"), "endOfLife")
            status = eol_status(eol, warn_days=within_days)
            if status in ("eol", "eol_soon"):
                out.append({
                    "id": n["id"], "name": n["name"], "endOfLife": eol, "eolStatus": status,
                    "usedByApplications": [
                        x["node"]["factSheet"]["name"]
                        for x in (n.get("relITComponentToApplication") or {}).get("edges", [])
                    ],
                })
        return sorted(out, key=lambda c: c["endOfLife"] or "")
