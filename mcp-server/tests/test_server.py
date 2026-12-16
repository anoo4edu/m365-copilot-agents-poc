"""End-to-end tests through the real MCP protocol (in-memory client <-> server)."""

import json
from datetime import date

import httpx
import pytest
import respx
from mcp.client.client import Client

from enterprise_mcp.backends.leanix import MockLeanIX, eol_status
from enterprise_mcp.backends.servicenow import (
    FallbackServiceNow,
    LiveServiceNow,
    MockServiceNow,
    priority_from,
)
from enterprise_mcp.config import Settings
from enterprise_mcp.server import create_server


@pytest.fixture
def server():
    return create_server(Settings(backend_mode="mock", leanix_mode="mock", servicenow_mode="mock",
                                  mock_db_path=":memory:"))


def payload(result) -> dict:
    assert not result.is_error, result
    if result.structured_content is not None:
        return result.structured_content
    return json.loads(result.content[0].text)


async def test_lists_all_tools(server):
    async with Client(server) as c:
        names = {t.name for t in (await c.list_tools()).tools}
    assert names == {
        "leanix_search_applications", "leanix_get_application", "leanix_find_eol_components",
        "servicenow_search_incidents", "servicenow_get_incident", "servicenow_create_incident",
        "servicenow_list_changes", "assess_application_risk",
    }


async def test_search_and_get_application(server):
    async with Client(server) as c:
        res = payload(await c.call_tool("leanix_search_applications", {"query": "order management"}))
        assert {a["name"] for a in res["applications"]} == {"Legacy Order Entry", "Order Management Platform"}
        app = payload(await c.call_tool("leanix_get_application", {"application": "WMS"}))
    assert app["found"] and app["name"] == "Warehouse Management System"
    assert {c["name"] for c in app["itComponents"]} == {".NET 8", "SQL Server 2016", "Windows Server 2016"}


async def test_unknown_application(server):
    async with Client(server) as c:
        res = payload(await c.call_tool("leanix_get_application", {"application": "Does Not Exist"}))
    assert res["found"] is False


async def test_eol_components(server):
    async with Client(server) as c:
        res = payload(await c.call_tool("leanix_find_eol_components", {"within_days": 365}))
    names = {c["name"] for c in res["components"]}
    assert "SQL Server 2016" in names and "Red Hat Enterprise Linux 9" not in names


async def test_incidents_and_create(server):
    async with Client(server) as c:
        res = payload(await c.call_tool("servicenow_search_incidents", {"application": "Customer Portal"}))
        assert res["count"] == 2
        created = payload(await c.call_tool("servicenow_create_incident", {
            "short_description": "Portal invoices page returns 500",
            "description": "Reported via Copilot", "application": "Customer Portal", "urgency": 1, "impact": 2,
        }))
        assert created["number"] == "INC0010010" and created["priority"] == "2 - High"
        again = payload(await c.call_tool("servicenow_get_incident", {"number": "INC0010010"}))
        assert again["found"] and again["state"] == "New"


async def test_risk_assessment(server):
    async with Client(server) as c:
        wms = payload(await c.call_tool("assess_application_risk", {"application": "WMS"}))
        hr = payload(await c.call_tool("assess_application_risk", {"application": "HR Self-Service"}))
    assert wms["risk"]["level"] == "high" and wms["risk"]["score"] > hr["risk"]["score"]
    assert hr["risk"]["level"] == "low"
    assert any("INC0010003" in f for f in wms["risk"]["findings"])


def test_eol_status_and_priority():
    today = date(2026, 12, 16)
    assert eol_status("2026-07-14", today) == "eol"
    assert eol_status("2027-01-12", today) == "eol_soon"
    assert eol_status("2032-05-31", today) == "supported"
    assert eol_status(None, today) == "unknown"
    assert priority_from(1, 1) == "1" and priority_from(3, 3) == "5"


async def test_mock_leanix_today_injection():
    lx = MockLeanIX(today=date(2020, 1, 1))
    assert await lx.find_eol_components(365) == []


@respx.mock
async def test_fallback_when_pdi_hibernates():
    respx.get("https://dev00000.service-now.com/api/now/table/incident").mock(
        return_value=httpx.Response(200, html="<html>Your instance is hibernating</html>")
    )
    snow = FallbackServiceNow(LiveServiceNow("dev00000", "admin", "x"), MockServiceNow(":memory:"))
    res = await snow.search_incidents(application="WMS Linz")
    assert res == [] or res[0]["source"].startswith("servicenow-mock (fallback")
    res = await snow.search_incidents(application="Warehouse")
    assert res and res[0]["source"].startswith("servicenow-mock (fallback")


@respx.mock
async def test_live_servicenow_maps_table_api():
    respx.get("https://dev00000.service-now.com/api/now/table/incident").mock(
        return_value=httpx.Response(200, json={"result": [{
            "number": "INC0000001", "short_description": "Email down", "priority": "1 - Critical",
            "state": "New", "cmdb_ci": "Exchange", "opened_at": "2026-12-16 10:00:00"}]})
    )
    res = await LiveServiceNow("dev00000", "admin", "x").search_incidents(application="Exchange")
    assert res[0]["number"] == "INC0000001" and res[0]["source"] == "servicenow-live"
