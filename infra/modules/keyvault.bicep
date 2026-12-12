// Key Vault (RBAC). The keys of the existing services are copied here from the resources themselves,
// so they never pass through the repo or a terminal. scripts/deploy.py adds the generated secrets.
param location string
param name string
param foundryName string
param docintelName string
param searchName string
param appInsightsName string
param appPrincipalId string
param evalsPrincipalId string
param deployerObjectId string

var secretsUser = '4633458b-17de-408a-b874-0445c86b69e6'
var secretsOfficer = 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7'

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

resource vault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: name
  location: location
  properties: {
    sku: { family: 'A', name: 'standard' }
    tenantId: subscription().tenantId
    enableRbacAuthorization: true
    enabledForTemplateDeployment: true // the Postgres password is read with getSecret
    softDeleteRetentionInDays: 7
  }
}

resource foundryKey 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: vault
  name: 'foundry-api-key'
  properties: { value: foundry.listKeys().key1 }
}
resource docintelKey 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: vault
  name: 'docintel-key'
  properties: { value: docintel.listKeys().key1 }
}
// A query key: the apps only search. make index, which needs the admin key, stays a local command.
resource searchKey 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: vault
  name: 'search-query-key'
  properties: { value: search.listQueryKeys().value[0].key }
}
resource appInsightsConnection 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: vault
  name: 'appinsights-connection-string'
  properties: { value: appInsights.properties.ConnectionString }
}

resource appReads 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: vault
  name: guid(vault.id, appPrincipalId, secretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', secretsUser)
    principalId: appPrincipalId
    principalType: 'ServicePrincipal'
  }
}

resource deployerWrites 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: vault
  name: guid(vault.id, deployerObjectId, secretsOfficer)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', secretsOfficer)
    principalId: deployerObjectId
    principalType: 'User'
  }
}

// Eval CI reads the three model and search keys and nothing else: scoped to each secret, so a pull
// request's workflow cannot read the database password, the demo passwords or the signing key.
resource evalsReadsFoundry 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: foundryKey
  name: guid(foundryKey.id, evalsPrincipalId, secretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', secretsUser)
    principalId: evalsPrincipalId
    principalType: 'ServicePrincipal'
  }
}
resource evalsReadsDocintel 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: docintelKey
  name: guid(docintelKey.id, evalsPrincipalId, secretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', secretsUser)
    principalId: evalsPrincipalId
    principalType: 'ServicePrincipal'
  }
}
resource evalsReadsSearch 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: searchKey
  name: guid(searchKey.id, evalsPrincipalId, secretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', secretsUser)
    principalId: evalsPrincipalId
    principalType: 'ServicePrincipal'
  }
}

output vaultUri string = vault.properties.vaultUri
