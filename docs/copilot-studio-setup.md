# Copilot Studio setup – step by step

Prerequisites:
- The MCP server is deployed and you know its URL and API key (see README → Deploy).
- You can sign in to **copilotstudio.microsoft.com** as `a.malhotra@atsewa.com`, using the Copilot Studio trial.
- Your user has the Power Apps / Power Automate Premium licenses (redeemed from partner benefits).

## 1. Start the Copilot Studio trial
1. Open https://copilotstudio.microsoft.com and sign in with `a.malhotra@atsewa.com`.
2. Accept the free trial. If you're asked about an environment, use the default one, or create **"PoC – Copilot Agents"** (region Europe) in the Power Platform admin center.

## 2. Connect the MCP server (pick one option)

### Option 1: MCP onboarding wizard (recommended, about 2 minutes)
1. Create (or open) the agent → **Tools** → **Add a tool** → **New tool** → **Model Context Protocol**.
2. Fill in:
   - **Server name:** `Enterprise IT LeanIX ServiceNow`. It must be unique: the wizard creates a custom connector in the background, and a duplicate name fails.
   - **Server description:** `Application portfolio (SAP LeanIX) and incidents/changes (ServiceNow) for Contoso.`
   - **Server URL:** `https://<container-app-fqdn>/mcp`
   - **Authentication:** **API key** → **Header**, header name **`x-api-key`**
3. **Create** → **Create a new connection** → paste the API key → **Add to agent**.

### Option 2: Custom connector in Power Apps (shows connector skills)
1. Power Apps (make.powerapps.com) → same environment → **Custom connectors** → **New custom connector** → **Import an OpenAPI file**.
2. Upload `copilot-studio/connector/enterprise-mcp.swagger.yaml`, after replacing `HOST` with the Container App FQDN.
3. Security tab: **API Key**, parameter label `API Key`, name `x-api-key`, location **Header** → **Create connector**.
4. In Copilot Studio: **Tools** → **Add a tool** → **Model Context Protocol** → select the connector.

## 3. Configure the agent
Use the values in [`copilot-studio/agent-instructions.md`](../copilot-studio/agent-instructions.md): name, description, instructions and starter prompts.
- **Settings → Generative AI → Orchestration: Generative** (required for MCP).
- Turn off **Web search** and **Use general knowledge**.

## 4. Test
In the **Test** pane:
1. `Is the Warehouse Management System at risk?` → the agent should call `assess_application_risk` and return "high", mentioning the SQL Server 2016 end-of-life, INC0010003 and CHG0030002.
2. `Which technology goes end-of-life in the next 12 months?`
3. `Create an incident: Customer Portal invoice page shows error 500, urgency 1` → the agent shows the ticket draft and asks for confirmation. After you say "yes" it returns a new number (INC0010010 in mock mode).

Use the **activity map** to show which MCP tool was called with which arguments. This is a strong demo moment.

## 5. Publish to Teams / Microsoft 365 Copilot
1. **Publish** → **Channels** → **Teams and Microsoft 365 Copilot** → **Add channel** → **Turn on Teams / Microsoft 365**.
2. **See agent in Teams** → **Add**.
3. Users with a Microsoft 365 Copilot license also see it in the Microsoft 365 Copilot agent store. Your tenant has no M365 Copilot license, so demo it in **Teams**.

## 6. Optional: Foundry agent as a connected agent (multi-agent)
Copilot Studio can call an Azure AI Foundry agent as a connected agent. This shows *low-code orchestrator + pro-code specialist*: the Copilot Studio agent handles the conversation and the Foundry agent (`it-landscape-advisor`) does the deeper analysis. Add it via **Agents** → **Add an agent** → **Connect to an external agent** → **Azure AI Foundry**, using the project endpoint from the Bicep output.

## Troubleshooting
| Symptom | Fix |
|---|---|
| Wizard fails: "connector already exists" | Use a new unique server name, or delete the old custom connector in Power Apps. |
| Tools list is empty | Check `https://<fqdn>/healthz`, the API key and that the URL ends in `/mcp`. The first call after idle can take about 10 s (scale-to-zero). |
| 401 errors | Wrong or missing `x-api-key` in the connection → **Tools** → the tool → **Manage connection**. |
| Agent answers without calling tools | Generative orchestration must be on, and general knowledge off. Make the tool description and instructions more explicit. |
