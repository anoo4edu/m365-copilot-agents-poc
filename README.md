# M365 Copilot Agents PoC – LeanIX + ServiceNow via MCP

An enterprise AI agent proof of concept on the Microsoft stack:

- **Microsoft Copilot Studio** agent ("IT Landscape Assistant") in Teams / Microsoft 365 Copilot
- **Azure AI Foundry** agent ("IT Landscape Advisor"), code-first with human-in-the-loop approvals
- A custom **MCP server** that connects both agents to **SAP LeanIX** (enterprise architecture) and **ServiceNow** (ITSM)
- **Git + DevOps**: tests, Bicep infrastructure-as-code, GitHub Actions and Azure DevOps pipelines

> Scenario: *"Is the Warehouse Management System at risk?"* The agent combines LeanIX data (mission-critical app on SQL Server 2016, which is past end-of-life) with ServiceNow data (an open P1 incident and a high-risk migration change next month). It explains the risk in business terms and can raise a ServiceNow incident after the user confirms.

```mermaid
flowchart LR
  U[User in Teams / M365 Copilot] --> CS[Copilot Studio agent]
  D[Developer / CLI] --> FA[Azure AI Foundry agent]
  CS -- MCP over Streamable HTTP<br/>custom connector, x-api-key --> MCP
  FA -- MCP tool<br/>approval for write tools --> MCP
  subgraph Azure [Azure – rg-copilot-agents-poc, Sweden Central]
    MCP[Enterprise MCP server<br/>Container Apps, scale-to-zero]
    FA
    LA[(Log Analytics)]
  end
  MCP -- GraphQL --> LX[SAP LeanIX<br/>mock or live]
  MCP -- REST Table API --> SN[ServiceNow PDI<br/>live with mock fallback]
  MCP -.-> LA
```

## Repository layout

| Path | What |
|---|---|
| `mcp-server/` | Python MCP server (MCP SDK 2.x): 8 tools, mock/live/fallback backends, SQLite mock DB, tests, Dockerfile |
| `foundry-agent/` | Azure AI Foundry prompt agent (azure-ai-projects 2.x) using the MCP server; deploy/chat/publish CLI |
| `copilot-studio/` | MCP custom connector (Swagger) and agent instructions/starter prompts for Copilot Studio |
| `infra/` | Bicep: Log Analytics, Container Apps environment + app, AI Foundry resource/project/model |
| `.github/workflows/`, `pipelines/` | CI/CD for GitHub Actions and Azure DevOps |
| `docs/` | Architecture, Copilot Studio setup guide, demo script, setup log |

## MCP tools

| Tool | System | Type |
|---|---|---|
| `leanix_search_applications` | LeanIX | read |
| `leanix_get_application` | LeanIX | read |
| `leanix_find_eol_components` | LeanIX | read |
| `servicenow_search_incidents` | ServiceNow | read |
| `servicenow_get_incident` | ServiceNow | read |
| `servicenow_list_changes` | ServiceNow | read |
| `servicenow_create_incident` | ServiceNow | **write** (requires user confirmation) |
| `assess_application_risk` | both | read (rule-based score; the LLM explains it and doesn't invent it) |

## Quick start (local, about 2 minutes)

```bash
cd mcp-server
pip install -e ".[dev]"
pytest -q                                   # 10 tests through the real MCP protocol
MCP_API_KEY=dev-key enterprise-mcp &        # http://localhost:8000/mcp
python scripts/smoke_test.py http://localhost:8000/mcp dev-key
```

Inspect it interactively with the MCP Inspector: `npx @modelcontextprotocol/inspector`, then connect via Streamable HTTP to `http://localhost:8000/mcp` with the header `x-api-key: dev-key`.

## Deploy to Azure

```bash
az login
az deployment group create -g rg-copilot-agents-poc -f infra/main.bicep -p infra/main.parameters.json \
  -p mcpImage=ghcr.io/<github-user>/enterprise-mcp:latest -p mcpApiKey=<secret>
```
Or run the `ci-cd` workflow with **deploy = true**. The outputs are the MCP URL and the Foundry project endpoint.

Then:
1. **Foundry agent:** `cd foundry-agent && cp .env.example .env` (fill in the values) → `python agent.py deploy` → `python agent.py chat`
2. **Copilot Studio agent:** follow [docs/copilot-studio-setup.md](docs/copilot-studio-setup.md)

## Switching to real systems

| Variable | Values |
|---|---|
| `SERVICENOW_MODE` | `mock` (default), `live`, `fallback` (live, with mock data if the PDI is asleep) |
| `SERVICENOW_INSTANCE` / `_USER` / `_PASSWORD` | e.g. `dev12345`, `admin`, … (free PDI from developer.servicenow.com) |
| `LEANIX_MODE` | `mock` (default) or `live` (with `LEANIX_HOST` and `LEANIX_API_TOKEN`) |

## Cost

Designed to run on a Microsoft partner Azure credit: Container Apps scale to zero, Log Analytics capped at 0.1 GB per day, and the model is pay-per-token with a 10k TPM quota. A €50 monthly budget alert on the resource group warns at 50/80/100%. Expected PoC cost: **under €10 per month**. Tear down with `az group delete -n rg-copilot-agents-poc`.

## Security notes
- The MCP endpoint requires `x-api-key`. Only `/healthz` is open. For production, use Entra ID (OAuth) on the connector and the Foundry project connection.
- AI Foundry uses Entra ID only (`disableLocalAuth: true`). The container runs as a non-root user. Secrets are stored as Container App secrets.
- The write tool has `destructive_hint=false`, requires approval in Foundry, and must be confirmed by the user in Copilot Studio.
- All data in this repo is fictional demo data ("Contoso Manufacturing AG").
