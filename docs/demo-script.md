# 10-minute demo script (interview / client walkthrough)

**Story:** "Our architects and IT ops ask the same questions every week: which apps are at risk, what goes end-of-life, what's broken right now. The answers live in two systems, LeanIX and ServiceNow. This agent brings them together in Teams."

| # | Show | Say |
|---|---|---|
| 1 | Architecture diagram (README) | One MCP server and two agent platforms: low-code Copilot Studio for business users, pro-code Azure AI Foundry for developers. Same tools, no duplicated integration. |
| 2 | Teams → agent: *"Which technology goes end-of-life in the next 12 months?"* | It pulls from LeanIX. Point out the source citation and the affected applications. |
| 3 | *"Is the Warehouse Management System at risk?"* → activity map | One tool call combines both systems. The score is deterministic code, and the LLM only explains it, so it's auditable. |
| 4 | *"Create an incident for the WMS SQL Server end-of-life, urgency 2"* | Human in the loop: the agent shows a draft and asks "Shall I create this?". After yes, it returns the ticket number. In ServiceNow (PDI), show the new incident. |
| 5 | Terminal: `python agent.py chat` (Foundry) → the same question → approval prompt | Same MCP server, pro-code agent, versioned in Git, approval policy in the agent definition. |
| 6 | GitHub Actions run, Bicep, budget alert | Tests through the real MCP protocol, IaC, OIDC deploy, scale-to-zero and a €50 budget guardrail. |
| 7 | `docs/architecture.md` → production hardening | Entra ID OAuth, APIM, OBO for ServiceNow, Foundry evaluations, DLP. Shows the path from PoC to enterprise. |

**Backup:** If the ServiceNow PDI is asleep, the fallback mode answers from demo data and says so. The demo doesn't break.
