#!/usr/bin/env bash
# One-time setup of the Foundry agent (run in Azure Cloud Shell or any shell with `az login`).
#  1. Grants the signed-in user "Foundry User" (formerly "Azure AI User") on the Foundry project
#     (data-plane access to agents; Owner/Contributor alone has no data actions).
#  2. Stores the MCP API key as a project connection (Custom keys) so it is not saved in the agent.
#  3. Writes foundry-agent/.env and deploys the agent.
set -euo pipefail

RG=${RG:-rg-copilot-agents-poc}
DEPLOYMENT=${DEPLOYMENT:-poc-initial-2}
CONNECTION=${CONNECTION:-enterprise-mcp-key}
cd "$(dirname "$0")"

out=$(az deployment group show -g "$RG" -n "$DEPLOYMENT" --query properties.outputs -o json)
MCP_URL=$(jq -r .mcpUrl.value <<<"$out")
PROJECT_ENDPOINT=$(jq -r .foundryProjectEndpoint.value <<<"$out")
MODEL=$(jq -r .modelDeployment.value <<<"$out")
ACCOUNT=$(sed -E 's#https://([^.]+)\..*#\1#' <<<"$PROJECT_ENDPOINT")
PROJECT=${PROJECT_ENDPOINT##*/}
SUB=$(az account show --query id -o tsv)
PROJECT_ID="/subscriptions/$SUB/resourceGroups/$RG/providers/Microsoft.CognitiveServices/accounts/$ACCOUNT/projects/$PROJECT"

ROLE=${ROLE:-Foundry User}
echo "== 1. Role assignment: $ROLE on $PROJECT"
USER_ID=$(az ad signed-in-user show --query id -o tsv)
if [ -n "$(az role assignment list --assignee "$USER_ID" --role "$ROLE" --scope "$PROJECT_ID" --query '[0].id' -o tsv)" ]; then
  echo "   (already assigned)"
else
  az role assignment create --assignee-object-id "$USER_ID" --assignee-principal-type User \
    --role "$ROLE" --scope "$PROJECT_ID" -o none
fi

echo "== 2. Project connection '$CONNECTION' (Custom keys: x-api-key)"
MCP_KEY=$(az containerapp secret show -g "$RG" -n ca-enterprise-mcp --secret-name mcp-api-key --query value -o tsv)
body=$(jq -n --arg url "$MCP_URL" --arg key "$MCP_KEY" '{properties: {
  category: "CustomKeys", authType: "CustomKeys", target: $url, isSharedToAll: true,
  credentials: {keys: {"x-api-key": $key}}, metadata: {purpose: "Enterprise MCP server (LeanIX + ServiceNow)"}}}')
az rest --method put -o none \
  --url "https://management.azure.com$PROJECT_ID/connections/$CONNECTION?api-version=2025-06-01" \
  --body "$body"
unset MCP_KEY body

echo "== 3. Write .env and deploy the agent"
cat > .env <<EOF
FOUNDRY_PROJECT_ENDPOINT=$PROJECT_ENDPOINT
FOUNDRY_MODEL_DEPLOYMENT=$MODEL
FOUNDRY_AGENT_NAME=it-landscape-advisor
MCP_SERVER_URL=$MCP_URL
FOUNDRY_MCP_CONNECTION_ID=$CONNECTION
EOF
pip install -q --user -r requirements.txt
echo "   waiting 90s for the role assignment to propagate..."; sleep 90
python3 agent.py deploy
