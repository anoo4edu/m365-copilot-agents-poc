"""Enterprise MCP server.

Exposes SAP LeanIX (enterprise architecture) and ServiceNow (IT service management) as MCP tools
over Streamable HTTP, so that both Microsoft Copilot Studio and Azure AI Foundry agents can use them.

Run locally:   enterprise-mcp            (http://localhost:8000/mcp)
Health check:  GET /healthz
"""

from __future__ import annotations

import logging
from typing import Annotated, Any, Literal

import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from pydantic import Field
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import __version__
from .backends.leanix import LeanIXBackend, LiveLeanIX, MockLeanIX
from .backends.servicenow import FallbackServiceNow, LiveServiceNow, MockServiceNow, ServiceNowBackend
from .config import Settings, get_settings

log = logging.getLogger("enterprise_mcp")

INSTRUCTIONS = """\
Tools for an enterprise IT landscape (company: Contoso Manufacturing AG).
- leanix_* tools: application portfolio from SAP LeanIX (lifecycle, owners, business criticality,
  technology components with end-of-life dates, interfaces).
- servicenow_* tools: incidents and change requests from ServiceNow.
- assess_application_risk: combines both into one risk assessment for an application.
Always name the source system in answers. Only call servicenow_create_incident after the user
has explicitly confirmed the ticket text.
"""

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=True)


def build_backends(settings: Settings) -> tuple[LeanIXBackend, ServiceNowBackend]:
    leanix: LeanIXBackend
    if settings.leanix_mode == "live":
        leanix = LiveLeanIX(settings.leanix_host, settings.leanix_api_token)
    else:
        leanix = MockLeanIX()

    snow: ServiceNowBackend
    mock_snow = MockServiceNow(settings.mock_db_path)
    if settings.servicenow_mode == "live":
        snow = LiveServiceNow(settings.servicenow_instance, settings.servicenow_user, settings.servicenow_password)
    elif settings.servicenow_mode == "fallback":
        live = LiveServiceNow(settings.servicenow_instance, settings.servicenow_user, settings.servicenow_password)
        snow = FallbackServiceNow(live, mock_snow)
    else:
        snow = mock_snow
    return leanix, snow


def _risk_assessment(app: dict[str, Any], incidents: list[dict], changes: list[dict]) -> dict[str, Any]:
    """Transparent, rule-based scoring (0-100). Deterministic on purpose: the LLM explains, it doesn't invent."""
    score, findings = 0, []
    crit_weight = {"missionCritical": 1.5, "businessCritical": 1.25}.get(app.get("businessCriticality") or "", 1.0)

    for c in app.get("itComponents", []):
        if c["eolStatus"] == "eol":
            score += 25
            findings.append(f"{c['name']} is past end-of-life ({c['endOfLife']}).")
        elif c["eolStatus"] == "eol_soon":
            score += 12
            findings.append(f"{c['name']} reaches end-of-life soon ({c['endOfLife']}).")

    p1 = [i for i in incidents if str(i.get("priority", "")).startswith("1")]
    p2 = [i for i in incidents if str(i.get("priority", "")).startswith("2")]
    if p1:
        score += 20 * len(p1)
        findings.append(f"{len(p1)} open critical (P1) incident(s): " + ", ".join(i["number"] for i in p1) + ".")
    if p2:
        score += 8 * len(p2)
        findings.append(f"{len(p2)} open high (P2) incident(s): " + ", ".join(i["number"] for i in p2) + ".")

    high_risk_changes = [c for c in changes if str(c.get("risk", "")).lower().startswith("high")]
    if high_risk_changes:
        score += 10 * len(high_risk_changes)
        findings.append(
            "Upcoming high-risk change(s): " + ", ".join(f"{c['number']} ({c['start_date'][:10]})" for c in high_risk_changes) + "."
        )
    if app.get("lifecycle") == "phaseOut":
        findings.append(f"Application is being phased out; successor: {app.get('successor') or 'not defined'}.")
    if app.get("technicalFit") in ("inappropriate", "unreasonable"):
        score += 5
        findings.append(f"Technical fit rated '{app['technicalFit']}' in LeanIX.")

    score = min(100, round(score * crit_weight))
    level = "high" if score >= 60 else "medium" if score >= 30 else "low"
    return {"score": score, "level": level, "findings": findings,
            "scoring": "rule-based: EOL components, open P1/P2 incidents, high-risk changes, technical fit, "
                       "weighted by business criticality"}


def create_server(settings: Settings | None = None) -> MCPServer:
    settings = settings or get_settings()
    leanix, snow = build_backends(settings)

    mcp = MCPServer(
        name="enterprise-mcp",
        title="Enterprise Architecture & ITSM (LeanIX + ServiceNow)",
        instructions=INSTRUCTIONS,
        version=__version__,
    )

    # ------------------------------------------------------------------------------------ LeanIX
    @mcp.tool(annotations=READ_ONLY)
    async def leanix_search_applications(
        query: Annotated[str, Field(description="Free text, e.g. 'order', 'finance', 'portal'. Empty = all.")] = "",
        lifecycle: Annotated[
            Literal["plan", "phaseIn", "active", "phaseOut", "endOfLife"] | None,
            Field(description="Optional lifecycle filter"),
        ] = None,
    ) -> dict[str, Any]:
        """Search the application portfolio in SAP LeanIX. Returns id, name, lifecycle, criticality and owner."""
        apps = await leanix.search_applications(query, lifecycle)
        return {"count": len(apps), "applications": apps, "source": leanix.source}

    @mcp.tool(annotations=READ_ONLY)
    async def leanix_get_application(
        application: Annotated[str, Field(description="Application name, alias or LeanIX id, e.g. 'WMS'")],
    ) -> dict[str, Any]:
        """Get the full LeanIX fact sheet of one application: lifecycle, owner, business capabilities,
        technology components (with end-of-life status), interfaces and successor."""
        app = await leanix.get_application(application)
        if not app:
            return {"found": False, "message": f"No application '{application}' found in LeanIX.",
                    "hint": "Use leanix_search_applications to list valid names."}
        return {"found": True, **app}

    @mcp.tool(annotations=READ_ONLY)
    async def leanix_find_eol_components(
        within_days: Annotated[int, Field(ge=0, le=1825, description="Look-ahead window in days")] = 365,
    ) -> dict[str, Any]:
        """List technology components (IT components) that are already end-of-life or reach end-of-life
        within the given window, with the applications that use them."""
        comps = await leanix.find_eol_components(within_days)
        return {"count": len(comps), "components": comps, "source": leanix.source}

    # -------------------------------------------------------------------------------- ServiceNow
    @mcp.tool(annotations=READ_ONLY)
    async def servicenow_search_incidents(
        application: Annotated[str | None, Field(description="Application / configuration item name")] = None,
        priority: Annotated[Literal["1", "2", "3", "4", "5"] | None, Field(description="1 = critical")] = None,
        open_only: Annotated[bool, Field(description="Only open incidents (default)")] = True,
        limit: Annotated[int, Field(ge=1, le=50)] = 20,
    ) -> dict[str, Any]:
        """Search ServiceNow incidents, optionally by application (configuration item) and priority."""
        res = await snow.search_incidents(application=application, priority=priority, open_only=open_only, limit=limit)
        return {"count": len(res), "incidents": res}

    @mcp.tool(annotations=READ_ONLY)
    async def servicenow_get_incident(
        number: Annotated[str, Field(pattern=r"^[A-Za-z]{3}\d{7}$", description="e.g. INC0010003")],
    ) -> dict[str, Any]:
        """Get one ServiceNow incident by number."""
        inc = await snow.get_incident(number)
        return {"found": bool(inc), **(inc or {"message": f"Incident {number} not found."})}

    @mcp.tool(annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False,
                                          open_world_hint=True))
    async def servicenow_create_incident(
        short_description: Annotated[str, Field(min_length=5, max_length=160)],
        description: Annotated[str, Field(max_length=4000)],
        application: Annotated[str | None, Field(description="Affected application (configuration item)")] = None,
        urgency: Annotated[int, Field(ge=1, le=3, description="1 high, 2 medium, 3 low")] = 3,
        impact: Annotated[int, Field(ge=1, le=3, description="1 high, 2 medium, 3 low")] = 3,
        caller: Annotated[str | None, Field(description="Name or email of the reporting user")] = None,
    ) -> dict[str, Any]:
        """Create a new incident in ServiceNow. Only call this after the user confirmed the ticket text."""
        inc = await snow.create_incident(short_description, description, application, urgency, impact, caller)
        return {"created": True, **inc}

    @mcp.tool(annotations=READ_ONLY)
    async def servicenow_list_changes(
        application: Annotated[str | None, Field(description="Application / configuration item name")] = None,
        days_ahead: Annotated[int, Field(ge=1, le=365)] = 60,
    ) -> dict[str, Any]:
        """List upcoming change requests (planned maintenance, upgrades, migrations) in ServiceNow."""
        res = await snow.list_changes(application=application, days_ahead=days_ahead)
        return {"count": len(res), "changes": res}

    # ---------------------------------------------------------------------------------- combined
    @mcp.tool(annotations=READ_ONLY)
    async def assess_application_risk(
        application: Annotated[str, Field(description="Application name, alias or LeanIX id")],
    ) -> dict[str, Any]:
        """One-call risk assessment for an application: combines LeanIX (lifecycle, end-of-life technology,
        technical fit) with ServiceNow (open incidents, upcoming changes). Returns a 0-100 score,
        level, findings and the raw facts used."""
        app = await leanix.get_application(application)
        if not app:
            return {"found": False, "message": f"No application '{application}' found in LeanIX."}
        incidents = await snow.search_incidents(application=app["name"], open_only=True, limit=50)
        changes = await snow.list_changes(application=app["name"], days_ahead=90)
        return {
            "found": True,
            "application": {k: app.get(k) for k in ("id", "name", "lifecycle", "businessCriticality", "owner",
                                                     "technicalFit", "successor")},
            "risk": _risk_assessment(app, incidents, changes),
            "eolComponents": [c for c in app["itComponents"] if c["eolStatus"] in ("eol", "eol_soon")],
            "openIncidents": incidents,
            "upcomingChanges": changes,
            "sources": sorted({leanix.source, *(r["source"] for r in incidents + changes)}),
        }

    @mcp.custom_route("/healthz", methods=["GET"], include_in_schema=False)
    async def healthz(_: Request) -> JSONResponse:
        return JSONResponse({"status": "ok", "version": __version__,
                             "leanix": leanix.source, "servicenow": snow.source})

    return mcp


class ApiKeyMiddleware:
    """Pure-ASGI shared-secret check (header `x-api-key`). /healthz stays open for container probes."""

    def __init__(self, app, api_key: str):
        self.app, self.api_key = app, api_key.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] != "/healthz":
            headers = dict(scope.get("headers") or [])
            if headers.get(b"x-api-key") != self.api_key:
                resp = JSONResponse({"error": "unauthorized", "detail": "missing or invalid x-api-key"}, 401)
                return await resp(scope, receive, send)
        return await self.app(scope, receive, send)


def create_app(settings: Settings | None = None):
    settings = settings or get_settings()
    mcp = create_server(settings)
    security = (
        TransportSecuritySettings(enable_dns_rebinding_protection=True,
                                  allowed_hosts=[h.strip() for h in settings.allowed_hosts.split(",") if h.strip()])
        if settings.allowed_hosts
        else TransportSecuritySettings(enable_dns_rebinding_protection=False)
    )
    # stateless + JSON responses: scales horizontally on Azure Container Apps, works with Copilot Studio
    app = mcp.streamable_http_app(stateless_http=True, json_response=True, transport_security=security,
                                  host=settings.host)
    if settings.api_key:
        app = ApiKeyMiddleware(app, settings.api_key)
    else:
        log.warning("MCP_API_KEY not set - endpoint is unauthenticated (local development only)")
    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    s = get_settings()
    uvicorn.run(create_app(s), host=s.host, port=s.port, log_level="info")


if __name__ == "__main__":
    main()
