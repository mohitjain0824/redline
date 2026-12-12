// The apps' identity, and the two GitHub Actions identities (OIDC, no client secrets).
param location string
param githubSubjectPrefix string

var github = 'https://token.actions.githubusercontent.com'
var audience = ['api://AzureADTokenExchange']
var reader = 'acdd72a7-3385-48ef-bd42-f606fba81ae7'
var managedIdentityOperator = 'f1a07417-d97a-45cb-824c-7a7467783830'

resource app 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-redline-app'
  location: location
}

resource deploy 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-redline-deploy'
  location: location
}

resource evals 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: 'id-redline-evals'
  location: location
}

// deploy.yml runs in the "production" environment, so that is the only subject it accepts.
resource deployProduction 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = {
  parent: deploy
  name: 'github-production'
  properties: {
    issuer: github
    subject: '${githubSubjectPrefix}:environment:production'
    audiences: audience
  }
}

resource evalsPullRequest 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = {
  parent: evals
  name: 'github-pull-request'
  properties: {
    issuer: github
    subject: '${githubSubjectPrefix}:pull_request'
    audiences: audience
  }
}

resource evalsMain 'Microsoft.ManagedIdentity/userAssignedIdentities/federatedIdentityCredentials@2023-01-31' = {
  parent: evals
  name: 'github-main'
  properties: {
    issuer: github
    subject: '${githubSubjectPrefix}:ref:refs/heads/main'
    audiences: audience
  }
  dependsOn: [evalsPullRequest] // Azure rejects concurrent writes to one identity's credentials
}

resource deployReads 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(resourceGroup().id, deploy.id, reader)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', reader)
    principalId: deploy.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource deployAssignsAppIdentity 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: app
  name: guid(app.id, deploy.id, managedIdentityOperator)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', managedIdentityOperator)
    principalId: deploy.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

output appIdentityId string = app.id
output appPrincipalId string = app.properties.principalId
output deployPrincipalId string = deploy.properties.principalId
output deployClientId string = deploy.properties.clientId
output evalsPrincipalId string = evals.properties.principalId
output evalsClientId string = evals.properties.clientId
