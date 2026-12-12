// Redline in rg-redline-dev (ADR-006). Deployed only by scripts/deploy.py (make deploy), in two stages:
//   deployApps=false  identities, Key Vault (with the service keys), ACR, storage
//   deployApps=true   Postgres, Container Apps, Static Web App (needs the generated secrets and images)
// The Foundry, Document Intelligence, AI Search and Application Insights resources already exist
// and are only referenced.
targetScope = 'resourceGroup'

param location string = resourceGroup().location

@description('Postgres only. East US 2 refused the B1ms size for this subscription (ADR-006).')
param postgresLocation string
param deployApps bool = false

@description('Where the resource group budget alerts go; blank leaves the budget out.')
param budgetEmail string = ''

@description('Object ID of the person running make deploy; may write the generated secrets.')
param deployerObjectId string

@description('OIDC subject prefix of the GitHub repo (gh api repos/{o}/{r}/actions/oidc/customization/sub).')
param githubSubjectPrefix string

param foundryName string
param docintelName string
param searchName string
param appInsightsName string
param logAnalyticsName string

param apiImage string = ''
param mcpImage string = ''

@description('Settings that are not secret, as environment variables for api and worker.')
param appSettings object

var suffix = take(uniqueString(resourceGroup().id), 6)
var vaultName = 'kv-redline-${suffix}'

resource foundry 'Microsoft.CognitiveServices/accounts@2024-10-01' existing = {
  name: foundryName
}
resource docintel 'Microsoft.CognitiveServices/accounts@2024-10-01' existing = {
  name: docintelName
}
resource search 'Microsoft.Search/searchServices@2023-11-01' existing = {
  name: searchName
}
resource appInsights 'Microsoft.Insights/components@2020-02-02' existing = {
  name: appInsightsName
}

module budget 'modules/budget.bicep' = if (!empty(budgetEmail)) {
  params: {
    contactEmail: budgetEmail
  }
}

module identity 'modules/identity.bicep' = {
  params: {
    location: location
    githubSubjectPrefix: githubSubjectPrefix
  }
}

module vault 'modules/keyvault.bicep' = {
  params: {
    location: location
    name: vaultName
    foundryName: foundryName
    docintelName: docintelName
    searchName: searchName
    appInsightsName: appInsightsName
    appPrincipalId: identity.outputs.appPrincipalId
    evalsPrincipalId: identity.outputs.evalsPrincipalId
    deployerObjectId: deployerObjectId
  }
}

module registry 'modules/acr.bicep' = {
  params: {
    location: location
    name: 'redline${suffix}'
    appPrincipalId: identity.outputs.appPrincipalId
    deployPrincipalId: identity.outputs.deployPrincipalId
  }
}

module files 'modules/storage.bicep' = {
  params: {
    location: location
    name: 'redlinest${suffix}'
  }
}

resource existingVault 'Microsoft.KeyVault/vaults@2023-07-01' existing = {
  name: vaultName
}

module postgres 'modules/postgres.bicep' = if (deployApps) {
  params: {
    location: postgresLocation
    name: 'redline-pg-${suffix}'
    adminPassword: existingVault.getSecret('postgres-password')
  }
  dependsOn: [vault]
}

module web 'modules/web.bicep' = if (deployApps) {
  params: {
    location: location
    deployPrincipalId: identity.outputs.deployPrincipalId
  }
}

module apps 'modules/apps.bicep' = if (deployApps) {
  params: {
    location: location
    logAnalyticsName: logAnalyticsName
    appIdentityId: identity.outputs.appIdentityId
    deployPrincipalId: identity.outputs.deployPrincipalId
    vaultUri: vault.outputs.vaultUri
    registryServer: registry.outputs.loginServer
    storageAccountName: files.outputs.accountName
    shareName: files.outputs.shareName
    postgresHost: postgres!.outputs.host
    webOrigin: 'https://${web!.outputs.hostname}'
    apiImage: apiImage
    mcpImage: mcpImage
    appSettings: union(appSettings, {
      FOUNDRY_OPENAI_BASE_URL: 'https://${foundry.properties.customSubDomainName}.services.ai.azure.com/openai/v1/'
      DOCINTEL_ENDPOINT: docintel.properties.endpoint
      SEARCH_ENDPOINT: 'https://${search.name}.search.windows.net'
    })
  }
}

output vaultName string = vaultName
output registryName string = registry.outputs.name
output registryServer string = registry.outputs.loginServer
output deployClientId string = identity.outputs.deployClientId
output evalsClientId string = identity.outputs.evalsClientId
output foundryBaseUrl string = 'https://${foundry.properties.customSubDomainName}.services.ai.azure.com/openai/v1/'
output docintelEndpoint string = docintel.properties.endpoint
output searchEndpoint string = 'https://${search.name}.search.windows.net'
output appInsightsId string = appInsights.id
output apiUrl string = deployApps ? apps!.outputs.apiUrl : ''
output mcpUrl string = deployApps ? apps!.outputs.mcpUrl : ''
output webUrl string = deployApps ? 'https://${web!.outputs.hostname}' : ''
output webName string = deployApps ? web!.outputs.name : ''
