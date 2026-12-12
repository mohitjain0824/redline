param location string
param deployPrincipalId string

var contributor = 'b24988ac-6180-42a0-ab88-20f7382dd24c' // to read the SWA deployment token

resource site 'Microsoft.Web/staticSites@2023-12-01' = {
  name: 'redline-web'
  location: location
  sku: { name: 'Free', tier: 'Free' }
  properties: {}
}

resource deployUploads 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: site
  name: guid(site.id, deployPrincipalId, contributor)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', contributor)
    principalId: deployPrincipalId
    principalType: 'ServicePrincipal'
  }
}

output name string = site.name
output hostname string = site.properties.defaultHostname
