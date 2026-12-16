# Architecture & design decisions

## Components
| Component | Technology | Why |
|---|---|---|
| Conversational front end | Microsoft Copilot Studio, published to Teams / M365 Copilot | Where business users work. Low-code, governed by Power Platform DLP. |
| Pro-code agent | Azure AI Foundry prompt agent (azure-ai-projects 2.x, Responses API) | Versioned agent definition in Git, evaluations and tracing, can publish to M365. |
| Integration layer | Custom MCP server (Python, MCP SDK 2.x, Streamable HTTP, stateless) | One tool contract for **both** agent platforms. No per-platform connectors or duplicated logic. |
| Enterprise systems | SAP LeanIX (GraphQL), ServiceNow (REST Table API) | Systems named in the project brief. |
| Hosting | Azure Container Apps (consumption, scale-to-zero), Log Analytics | Cheap, managed TLS, revisions for blue/green. |
| IaC / CI-CD | Bicep, GitHub Actions (OIDC), Azure DevOps YAML | Repeatable and reviewable. No long-lived cloud secrets in CI. |

## Key decisions (ADR-style)
1. **MCP instead of separate connectors.** The same server serves Copilot Studio (custom connector `x-ms-agentic-protocol: mcp-streamable-1.0`) and Foundry (MCP tool). New tools appear in both agents without changes on the agent side.
2. **Stateless Streamable HTTP + JSON responses.** Copilot Studio supports only Streamable HTTP (SSE is deprecated). Stateless mode allows horizontal scaling and scale-to-zero.
3. **Deterministic risk scoring in code, not in the prompt.** `assess_application_risk` returns a rule-based score and findings. The LLM explains them and doesn't invent them. This makes results testable and auditable.
4. **Human-in-the-loop for writes.** The write tool is approval-gated in Foundry (`require_approval.always`) and confirmation-gated in Copilot Studio (instructions plus optional tool confirmation).
5. **Source transparency.** Every result carries `source` (`leanix-mock`, `servicenow-live`, `servicenow-mock (fallback: …)`). Agents are told to cite it.
6. **Mock / live / fallback per system.** The demo works without any external system, and the free ServiceNow PDI plugs in when available. A sleeping PDI degrades to mock instead of failing.
7. **Cost guardrails.** Scale-to-zero, a Log Analytics daily cap, a low TPM model quota, no ACR (GHCR instead) and a €50 budget alert.

## Production hardening (not in the PoC)
- Entra ID OAuth on the MCP endpoint (Copilot Studio connector with OAuth 2.0 and a Foundry project connection with managed identity) instead of an API key; APIM in front for rate limits and audit.
- Real persistence instead of SQLite (the mock only); Key Vault references for secrets; private networking.
- Per-user (on-behalf-of) access to ServiceNow so tickets carry the real caller and respect ACLs.
- Foundry evaluations (groundedness, tool-call accuracy) in the pipeline, and tracing to Application Insights.
- Power Platform DLP policy allowing only the approved MCP connector; ALM with solutions and pipelines across dev, test and prod.
