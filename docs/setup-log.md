# Setup Log – M365 Copilot / Azure AI Foundry / MCP PoC

Running log of every environment check, decision and setup step. It is the source for the final documentation.

---

## 2026-12-16 – Environment assessment (read-only, nothing changed)

### Microsoft AI Cloud Partner Program (Partner Center)
- Package: **Partner Success Core Benefits**. The invoice of 22.05.2026 covers 22.05.2026–21.05.2027 at €801.60 net, €961.92 gross.
- Azure credit: **USD 2,400**, "Classic benefit", expiry shown as **Jun 20**.
- Visual Studio Enterprise IDE: 8 seats, 2 assigned, 6 free.
- Cloud benefits:

| Benefit | Licenses | Status |
|---|---|---|
| Microsoft 365 Business Premium (no Teams) | 15 | Redeemed |
| Teams Enterprise | 15 | Redeemed |
| Power BI Premium | 15 | Redeemed |
| Project Plan 5 | 5 | Redeemed |
| **Power Apps Premium** | 8 | **Not redeemed** |
| **Power Automate Premium** | 8 | **Not redeemed** |
| Entra ID P2 | 15 | Not redeemed |
| Defender Suite / Defender for Endpoint P2 | 15 / 15 | Not redeemed |
| Dynamics 365 Sales Ent., BC Premium, sandboxes | various | Not redeemed |
| Dragon Copilot, Visio Plan 2, Windows 365 Ent. | 5 / 5 / 1 | Not redeemed |

- **Not in the package: Microsoft 365 Copilot and Copilot Studio capacity (Copilot Credits).** Copilot Studio capacity is only included in Partner Success Expanded.

### Microsoft 365 tenant (admin.cloud.microsoft)
- Tenant / directory: **atsewa.com**, admin a.malhotra@atsewa.com.
- Licenses in the tenant: Business Premium EEA (12/15 assigned), Teams EEA, Power BI Premium Per User, Project Plan 5, Power Automate Free, Fabric (Free), Business Central for IWs, Teams Rooms Basic, Teams Essentials.
- **No Microsoft 365 Copilot and no Copilot Studio license in the tenant.**

### Azure (portal.azure.com)
- Subscription: **"MCPP Subscription"**, ID `69c063af-d8b6-4c1d-aec9-cc44c9da743f`, Azure Plan (MCA), role **Owner**, status Active.
- Current cost: €0.00. The billing account summary shows €0.00 due.
- Existing resource (leave untouched): `invoice-reader-atsewa` (Document Intelligence) in `rg-invoice-automation`, East US.
- Open: the remaining credit balance could not be read from the portal. A budget alert is planned as a safety net.

### Conclusion
| Requirement from job description | Covered by | Cost |
|---|---|---|
| Copilot Studio agent | Copilot Studio **trial** or **pay-as-you-go** billing linked to the Azure subscription | €0 (trial) / a few € (PAYG) |
| Azure AI Foundry agent | Azure subscription (credit) | ~€1–5 for model tokens |
| MCP server (LeanIX + ServiceNow) | Azure Container Apps (consumption, free grant) | ~€0 |
| ServiceNow | Free Personal Developer Instance | €0 |
| LeanIX | Mock (no free instance exists) | €0 |
| Git + DevOps | GitHub (free) + optional Azure DevOps (free tier) | €0 |

---

## Decisions
- 2026-12-16: All docs, code and agent conversations in **English**.
- 2026-12-16: The user approves every major setup step before it is done.
- 2026-12-16: Browser: Claude in Chrome (the user's signed-in Chrome).

- 2026-12-16: Approved: activate Power Apps Premium + Power Automate Premium partner benefits.
- 2026-12-16: Approved: Copilot Studio via **free trial**.
- 2026-12-16: ServiceNow: **Option C – real PDI with automatic mock fallback** (the PDI sleeps when idle; the demo never breaks). Built on the mock first; the user signs up at developer.servicenow.com later.
- 2026-12-16: LeanIX: mocked (no free instance exists). The live GraphQL client is included for a real workspace.
- 2026-12-16: Budget alert recipient stays `a.malhotra@atsewa.com`.
- 2026-12-16: Budget alert: a budget only sends email warnings and spends nothing. Usage draws on the Azure credit first. Waiting for the user's go-ahead on the resource group.

## Setup steps performed

### 2026-12-16 – Power Automate Premium activation (BLOCKED)
1. Partner Center → Benefits → Cloud services → Power Automate Premium → Activate Benefits.
2. Activation link shown: `https://signup.microsoft.com/productkeystart` (redeem the product key there, in a private window, signed in as a.malhotra@atsewa.com).
3. Ticked "I have verified the tenant account" (a.malhotra@atsewa.com) → clicked **Get Keys**.
4. **Blocked by Microsoft's risk check:** error code **715-123160**, transaction ID `5253543a-570a-4405-bf4b-ab7a980400ae`. The message says that VPNs, VMs or tracking blockers can trigger it, and to retry after 24 h or contact support with the code. The automated browser session probably triggered it.
   → Next: the user runs "Get Keys" manually, with no VPN or ad-blocker, then redeems the key at signup.microsoft.com/productkeystart. Repeat for Power Apps Premium.

### 2026-12-16 – Power Apps Premium + Power Automate Premium redeemed (by user)
- The user redeemed both benefits manually in tenant atsewa.com. ✅

### 2026-12-16 – Azure resource group + budget
1. Portal → Create a resource group:
   - Subscription: MCPP Subscription
   - Name: **`rg-copilot-agents-poc`**
   - Region: **Sweden Central**
   - Tags: none ✅
2. Resource group → Cost Management → Budgets → Add:
   - Name: **`budget-copilot-agents-poc`**
   - Scope: `rg-copilot-agents-poc`
   - Reset: Monthly
   - Period: 12/1/2026 to 11/30/2028
   - Amount: **€50**
   - Alerts (actual cost): **50% (€25), 80% (€40), 100% (€50)**, sent to `a.malhotra@atsewa.com` ✅
   - The budget only sends notifications. It does not stop or reserve spend. Usage draws on the Azure credit first.

### 2026-12-16 – Code built and verified (no cloud changes)
- MCP server (Python, MCP SDK 2.3): 8 tools, mock/live/fallback backends, API-key auth, `/healthz`.
  - 10 tests pass, run through the real MCP protocol, including the PDI-hibernation fallback and ServiceNow Table API mapping.
  - HTTP smoke test passed: 401 without a key; `assess_application_risk("WMS")` → high, with 6 findings.
- Foundry agent definition (azure-ai-projects 2.12): MCP tool, with approval always required for `servicenow_create_incident`.
- Bicep builds and lints clean. The Docker image is built in CI (no Docker in the build sandbox).
- Git: initial commit `PoC: Copilot Studio + Azure AI Foundry agents over LeanIX/ServiceNow MCP server`.

CLI equivalent (for documentation / repeatability):
```bash
az group create -n rg-copilot-agents-poc -l swedencentral
az consumption budget create --budget-name budget-copilot-agents-poc \
  --resource-group rg-copilot-agents-poc --amount 50 --category cost --time-grain monthly \
  --start-date 2026-12-01 --end-date 2028-11-30
# (alert thresholds/recipients are easiest to set in the portal or via Bicep: see infra/)
```

### 2026-12-17 – GitHub repository + CI
1. The user created the GitHub account **anoo4edu** and linked GitHub in claude.ai. The Claude GitHub App was installed for this repo only.
2. Created a **public** repo: https://github.com/anoo4edu/m365-copilot-agents-poc (empty, no README/license, so the existing history could be pushed).
3. Pushed `main` with the full history (2 commits).
4. GitHub Actions `ci-cd` run #1: **success** in 49 s.
   - `test` (ruff + 10 pytest) ✅
   - `validate-infra` (bicep build + lint) ✅
   - `image` ✅
   - `deploy` skipped: it only runs manually with deploy = true.
5. Container image published, **public**: `ghcr.io/anoo4edu/enterprise-mcp:latest` (plus a tag per commit SHA). Azure can pull it without registry credentials.
6. `infra/main.parameters.json` now points to `ghcr.io/anoo4edu/enterprise-mcp:latest`.
- Note: GitHub warns that Node.js 20-based action versions are deprecated (non-blocking). Bump checkout/setup-python/docker actions to the latest majors in a later commit.

### 2026-12-17 – Azure deployment (option A: Cloud Shell)
1. Cloud Shell → Bash. Settings: **No storage account required** (ephemeral, €0), subscription MCPP Subscription, no VNet.
2. Registered resource providers (free): Microsoft.App, Microsoft.OperationalInsights, Microsoft.CognitiveServices, Microsoft.CloudShell.
3. Checked model availability in Sweden Central (`az cognitiveservices model list -l swedencentral`):
   - gpt-4.1-mini (2025-04-14) retires 2027-04-14, **before the project end (30.09.2027)** → not used.
   - **Chosen: gpt-5.4-mini (2026-03-17)**, GlobalStandard, retires 2027-09-21.
   - Because GPT-5 models don't accept `temperature`, it was removed from the Foundry agent definition.
4. Deployment `poc-initial` (00:25–00:47): everything succeeded **except** the Foundry project, which hit **RequestConflict** ("Another operation is in progress on the resource aif-…"). The project and the model deployment were created in parallel on the same AI Services account, and the account allows only one operation at a time.
   - Fix (commit `004383d`): `dependsOn: [ project ]` on the model deployment in `infra/main.bicep`.
   - Note: the first Container Apps environment in the region took about 20 minutes to provision. That's normal, not an error.
5. Re-ran as deployment `poc-initial-2` with the same API key → **Succeeded** (about 2 minutes; existing resources were unchanged).
   The API key was generated in Cloud Shell with `openssl rand -hex 24` and never shown in chat or logs. It's stored only as Container App secret `mcp-api-key`. To read it:
   `az containerapp secret show -g rg-copilot-agents-poc -n ca-enterprise-mcp --secret-name mcp-api-key --query value -o tsv`

**Deployed resources (rg-copilot-agents-poc, Sweden Central):**

| Resource | Name |
|---|---|
| Log Analytics | `log-copilotpoc-lj3geqlwdm22e` (30-day retention, 0.1 GB/day cap) |
| Container Apps environment | `cae-copilotpoc-lj3geqlwdm22e` (Consumption workload profile) |
| Container App (MCP server) | `ca-enterprise-mcp`, image `ghcr.io/anoo4edu/enterprise-mcp:latest`, 0–1 replicas |
| AI Foundry (AI Services) | `aif-copilotpoc-lj3geqlwdm22e` (Entra ID auth only) |
| Foundry project | `proj-it-landscape` |
| Model deployment | `gpt-5.4-mini` (GlobalStandard, 10k TPM) |

**Endpoints:**
- MCP: `https://ca-enterprise-mcp.purpletree-86f76416.swedencentral.azurecontainerapps.io/mcp`
- Health: `https://ca-enterprise-mcp.purpletree-86f76416.swedencentral.azurecontainerapps.io/healthz`
- Foundry project: `https://aif-copilotpoc-lj3geqlwdm22e.services.ai.azure.com/api/projects/proj-it-landscape`

**Verification (from Cloud Shell):**
- `/healthz` → 200 `{status: ok, leanix: leanix-mock, servicenow: servicenow-mock}`
- MCP initialize → protocol 2025-06-18. tools/list → 8 tools.
- `assess_application_risk("WMS")` → **high (100)**, sources leanix-mock + servicenow-mock. Findings:
  - .NET 8 past EOL (2026-11-10)
  - SQL Server 2016 past EOL
  - Windows Server 2016 EOL soon (2027-01-12)
  - P1 INC0010003
  - High-risk change CHG0030002
  - Technical fit "inappropriate"
- Auth: no key → **401**, wrong key → **401** ✅

### 2026-12-17 – Foundry agent setup and test
Script: `foundry-agent/setup_foundry_agent.sh`, run in Cloud Shell.
1. **Role assignment:** `Foundry User` for a.malhotra@atsewa.com (object id 2ca08074-…) at **project scope** `proj-it-landscape`.
   - Lesson learned: the old name "Azure AI User" no longer exists ("Role 'Azure AI User' doesn't exist"); Microsoft renamed it **Foundry User**. The first script version hid this error. It's fixed in commit `8362e06`.
   - Owner on the subscription is **not** enough: it has no data actions, so it fails with `.../agents/write` denied.
   - The new role took about 2–3 minutes to propagate. The script retries.
2. **Project connection** `enterprise-mcp-key`: category **CustomKeys**, target = MCP URL, key `x-api-key`. Created via ARM (`az rest PUT .../projects/proj-it-landscape/connections/enterprise-mcp-key?api-version=2025-06-01`). The key value was read from the Container App secret and never printed.
3. **Agent deployed:** `it-landscape-advisor` **version 1**. Model gpt-5.4-mini. One MCP tool (`enterprise_it`) using the project connection. Read tools need no approval; `servicenow_create_incident` **always** requires approval.

**Tests (Cloud Shell):**
- `agent.py ask "Is the Warehouse Management System at risk?"`
  - The agent called `assess_application_risk` via MCP and answered "high risk, 100/100".
  - It cited LeanIX and ServiceNow, named the EOL components, INC0010003 and CHG0030002, and owner Stefan Gruber.
  - It gave 3 next steps. ✅
- `agent.py chat` → "Create an incident: Customer Portal invoice page returns error 500 … urgency 1, impact 2":
  1. The agent first showed a **draft and asked for confirmation**. This is instruction-level human in the loop. ✅
  2. After "yes", Foundry raised an **mcp_approval_request** with the exact arguments, and the CLI asked "Approve? [y/N]". This is platform-level human in the loop. ✅
  3. After approval: **INC0010010** created (mock), priority "2 – High", state New, Service Desk. ✅
- Minor: the agent repeated "please confirm" twice in the draft. This is cosmetic; an instruction tweak can fix it later.

### 2026-12-17 – Copilot Studio account check (read-only)
- copilotstudio.microsoft.com opens as **a.malhotra@atsewa.com** (work account, tenant atsewa.com, tenant id 5a4f42a6-…).
- Environment: **atsewa.com (default)**, id `Default-5a4f42a6-1e61-4b56-920b-a5adf5a6f91f`. Dataverse: `org1bc566d8.crm4.dynamics.com`. Geo: **EU**. Type: Prod (default environment).
- Power Platform admin center → Licensing → **Copilot Studio**:
  - **0 Copilot Credits** (prepaid capacity 0)
  - **0 billing plans** (no pay-as-you-go)
  - Banner: "To use agents … set up a billing plan".
- M365 admin → Licenses:
  - **No Copilot Studio license and no trial** assigned.
  - Power Apps Premium 2/8 and Power Automate Premium 2/8 assigned. Business Premium 11/15.
- Licensing facts (Microsoft Learn / licensing guide):
  - Free trial: build and test in the test pane, **cannot publish**. 30 days, extendable by 30. Agents keep working up to 90 days after expiry.
  - Pay-as-you-go: billing plan per environment, linked to an Azure subscription and resource group, **$0.01 per Copilot Credit**, billed monthly in arrears. Publishing to Teams works. Makers need the Copilot Studio Author role.
