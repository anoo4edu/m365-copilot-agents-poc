// Infrastructure for the M365 Copilot / Azure AI Foundry / MCP PoC
// Deploy into the existing resource group (rg-copilot-agents-poc, Sweden Central):
//   az deployment group create -g rg-copilot-agents-poc -f infra/main.bicep -p infra/main.parameters.json \
//     -p mcpApiKey=<secret>
//
// Cost design (fits the partner Azure credit):
//   - Container Apps consumption plan, scale-to-zero  -> within the monthly free grant for a PoC
//   - Log Analytics pay-as-you-go, 30-day retention, daily cap 0.1 GB
//   - Azure AI Foundry: pay per token only (GlobalStandard deployment, low TPM quota)
//   - No container registry: image is pulled from GitHub Container Registry (free)

targetScope = 'resourceGroup'

@description('Short prefix for resource names')
@maxLength(12)
param prefix string = 'copilotpoc'

param location string = resourceGroup().location

@description('Container image for the MCP server, e.g. ghcr.io/<github-user>/enterprise-mcp:latest')
param mcpImage string

@secure()
@description('Shared secret clients must send in the x-api-key header')
param mcpApiKey string

@allowed(['mock', 'live', 'fallback'])
param serviceNowMode string = 'mock'
param serviceNowInstance string = ''
param serviceNowUser string = ''
@secure()
param serviceNowPassword string = ''

@description('Model to deploy in Azure AI Foundry (must be available in the region as GlobalStandard)')
param modelName string = 'gpt-5.4-mini'
param modelVersion string = '2026-03-17'
@description('Tokens-per-minute quota in thousands (10 = 10k TPM). Keep low for cost control.')
param modelCapacity int = 10

@description('Deploy the Azure AI Foundry resource + project + model')
param deployFoundry bool = true

var suffix = uniqueString(resourceGroup().id)
var tags = { project: 'm365-copilot-agents-poc', owner: 'a.malhotra@atsewa.com', costCenter: 'poc' }

// ------------------------------------------------------------------------------- observability
resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: 'log-${prefix}-${suffix}'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
    workspaceCapping: { dailyQuotaGb: json('0.1') }
  }
}

// ------------------------------------------------------------------------------- MCP server
resource cae 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-${prefix}-${suffix}'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

var snowSecrets = serviceNowMode == 'mock' ? [] : [{ name: 'snow-password', value: serviceNowPassword }]
var snowEnv = serviceNowMode == 'mock' ? [] : [
  { name: 'SERVICENOW_INSTANCE', value: serviceNowInstance }
  { name: 'SERVICENOW_USER', value: serviceNowUser }
  { name: 'SERVICENOW_PASSWORD', secretRef: 'snow-password' }
]

resource mcpApp 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'ca-enterprise-mcp'
  location: location
  tags: tags
  properties: {
    managedEnvironmentId: cae.id
    configuration: {
      ingress: {
        external: true
        targetPort: 8000
        transport: 'http'
        allowInsecure: false
      }
      secrets: concat([{ name: 'mcp-api-key', value: mcpApiKey }], snowSecrets)
    }
    template: {
      containers: [
        {
          name: 'enterprise-mcp'
          image: mcpImage
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: concat([
            { name: 'MCP_API_KEY', secretRef: 'mcp-api-key' }
            { name: 'LEANIX_MODE', value: 'mock' }
            { name: 'SERVICENOW_MODE', value: serviceNowMode }
          ], snowEnv)
          probes: [
            { type: 'Liveness', httpGet: { path: '/healthz', port: 8000 }, periodSeconds: 30 }
            { type: 'Readiness', httpGet: { path: '/healthz', port: 8000 }, periodSeconds: 10 }
          ]
        }
      ]
      scale: {
        minReplicas: 0 // scale to zero -> ~€0 when idle (first call after idle takes a few seconds)
        maxReplicas: 1 // mock DB is SQLite in the container: keep a single replica
        rules: [ { name: 'http', http: { metadata: { concurrentRequests: '20' } } } ]
      }
    }
  }
}

// ------------------------------------------------------------------------------- Azure AI Foundry
resource foundry 'Microsoft.CognitiveServices/accounts@2025-06-01' = if (deployFoundry) {
  name: 'aif-${prefix}-${suffix}'
  location: location
  tags: tags
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    allowProjectManagement: true
    customSubDomainName: 'aif-${prefix}-${suffix}'
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: true // Entra ID only, no API keys
  }
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = if (deployFoundry) {
  parent: foundry
  name: 'proj-it-landscape'
  location: location
  tags: tags
  identity: { type: 'SystemAssigned' }
  properties: {
    displayName: 'IT Landscape Agents'
    description: 'PoC: agents over LeanIX + ServiceNow via MCP'
  }
}

resource model 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = if (deployFoundry) {
  parent: foundry
  // The account allows only one operation at a time: creating the project and the model in parallel
  // fails with RequestConflict ("Another operation is in progress"), so serialise them.
  dependsOn: [ project ]
  name: modelName
  sku: { name: 'GlobalStandard', capacity: modelCapacity }
  properties: {
    model: { format: 'OpenAI', name: modelName, version: modelVersion }
    versionUpgradeOption: 'OnceNewDefaultVersionAvailable'
  }
}

output mcpUrl string = 'https://${mcpApp.properties.configuration.ingress.fqdn}/mcp'
output mcpFqdn string = mcpApp.properties.configuration.ingress.fqdn
output foundryProjectEndpoint string = deployFoundry ? 'https://${foundry.name}.services.ai.azure.com/api/projects/${project.name}' : ''
output modelDeployment string = deployFoundry ? model.name : ''
