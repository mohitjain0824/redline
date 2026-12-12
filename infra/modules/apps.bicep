// api, worker and mcp on Container Apps. Every secret is a Key Vault reference read with the apps'
// identity; all three scale to zero.
param location string
param logAnalyticsName string
param appIdentityId string
param deployPrincipalId string
param vaultUri string
param registryServer string
param storageAccountName string
param shareName string
param postgresHost string
param webOrigin string
param apiImage string
param mcpImage string
param appSettings object

var contributor = 'b24988ac-6180-42a0-ab88-20f7382dd24c' // az containerapp update

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' existing = {
  name: logAnalyticsName
}
resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: storageAccountName
}

resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: 'cae-redline'
  location: location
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

// Container Apps mounts Azure Files with the account key; it is the one key not held in Key Vault.
resource envStorage 'Microsoft.App/managedEnvironments/storages@2024-03-01' = {
  parent: env
  name: 'files'
  properties: {
    azureFile: {
      accountName: storage.name
      accountKey: storage.listKeys().keys[0].value
      shareName: shareName
      accessMode: 'ReadWrite'
    }
  }
}

var identity = {
  type: 'UserAssigned'
  userAssignedIdentities: { '${appIdentityId}': {} }
}
var registries = [{ server: registryServer, identity: appIdentityId }]

var secretNames = {
  FOUNDRY_API_KEY: 'foundry-api-key'
  DOCINTEL_KEY: 'docintel-key'
  SEARCH_API_KEY: 'search-query-key'
  APPLICATIONINSIGHTS_CONNECTION_STRING: 'appinsights-connection-string'
  POSTGRES_PASSWORD: 'postgres-password'
}
var apiSecretNames = union(secretNames, {
  DEMO_ANALYST_PASSWORD: 'demo-analyst-password'
  DEMO_MANAGER_PASSWORD: 'demo-manager-password'
})

var plainEnv = [for item in items(appSettings): { name: item.key, value: item.value }]
var sharedEnv = concat(plainEnv, [
  { name: 'POSTGRES_HOST', value: postgresHost }
  { name: 'POSTGRES_PORT', value: '5432' }
  { name: 'POSTGRES_USER', value: 'redline' }
  { name: 'POSTGRES_DB', value: 'redline' }
  { name: 'STORAGE_DIR', value: '/srv/storage' }
])
var secretEnv = [for item in items(secretNames): { name: item.key, secretRef: item.value }]
var apiSecretEnv = [for item in items(apiSecretNames): { name: item.key, secretRef: item.value }]
var sharedSecrets = [for item in items(secretNames): {
  name: item.value
  keyVaultUrl: '${vaultUri}secrets/${item.value}'
  identity: appIdentityId
}]
var apiSecrets = [for item in items(apiSecretNames): {
  name: item.value
  keyVaultUrl: '${vaultUri}secrets/${item.value}'
  identity: appIdentityId
}]

var filesVolume = {
  name: 'files'
  storageType: 'AzureFile'
  storageName: envStorage.name
  mountOptions: 'uid=1000,gid=1000,dir_mode=0770,file_mode=0660'
}
var filesMount = { volumeName: 'files', mountPath: '/srv/storage' }

resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'redline-api'
  location: location
  identity: identity
  properties: {
    managedEnvironmentId: env.id
    configuration: {
      ingress: { external: true, targetPort: 8000, transport: 'http', allowInsecure: false }
      registries: registries
      secrets: concat(apiSecrets, [
        {
          name: 'demo-signing-key'
          keyVaultUrl: '${vaultUri}secrets/demo-signing-key'
          identity: appIdentityId
        }
      ])
    }
    template: {
      containers: [
        {
          name: 'api'
          image: apiImage
          resources: { cpu: json('0.5'), memory: '1Gi' }
          env: concat(sharedEnv, apiSecretEnv, [
            { name: 'CORS_ORIGINS', value: webOrigin }
            { name: 'AUTH_KEY_DIR', value: '/srv/auth' }
          ])
          volumeMounts: [filesMount, { volumeName: 'auth', mountPath: '/srv/auth' }]
        }
      ]
      volumes: [
        filesVolume
        {
          name: 'auth'
          storageType: 'Secret'
          secrets: [{ secretRef: 'demo-signing-key', path: 'demo-signing-key.pem' }]
        }
      ]
      // One replica at most: the sign-in failure and chat limits are counted in memory.
      scale: { minReplicas: 0, maxReplicas: 1 }
    }
  }
}

resource worker 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'redline-worker'
  location: location
  identity: identity
  properties: {
    managedEnvironmentId: env.id
    configuration: {
      registries: registries
      secrets: sharedSecrets
    }
    template: {
      containers: [
        {
          name: 'worker'
          image: apiImage
          command: ['python', '-m', 'app.jobs.worker']
          resources: { cpu: json('1.0'), memory: '2Gi' }
          env: concat(sharedEnv, secretEnv)
          volumeMounts: [filesMount]
        }
      ]
      volumes: [filesVolume]
      // One replica at most: model calls are paced to the deployments' quota per process.
      scale: {
        minReplicas: 0
        maxReplicas: 1
        rules: [
          {
            name: 'jobs'
            custom: {
              type: 'postgresql'
              metadata: {
                host: postgresHost
                port: '5432'
                userName: 'redline'
                dbName: 'redline'
                sslmode: 'require'
                query: 'SELECT count(*) FROM jobs WHERE state IN (\'queued\',\'running\')'
                targetQueryValue: '1'
              }
              auth: [{ secretRef: 'postgres-password', triggerParameter: 'password' }]
            }
          }
        ]
      }
    }
  }
}

var apiHost = 'redline-api.${env.properties.defaultDomain}'
var mcpHost = 'redline-mcp.${env.properties.defaultDomain}'

// No credentials: each caller sends their own Redline token, which is passed to the API.
resource mcp 'Microsoft.App/containerApps@2024-03-01' = {
  name: 'redline-mcp'
  location: location
  identity: identity
  properties: {
    managedEnvironmentId: env.id
    configuration: {
      ingress: { external: true, targetPort: 8001, transport: 'http', allowInsecure: false }
      registries: registries
      secrets: [
        {
          name: 'appinsights-connection-string'
          keyVaultUrl: '${vaultUri}secrets/appinsights-connection-string'
          identity: appIdentityId
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'mcp'
          image: mcpImage
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
          env: [
            { name: 'REDLINE_API_URL', value: 'https://${apiHost}' }
            { name: 'MCP_ALLOWED_HOSTS', value: mcpHost }
            { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', secretRef: 'appinsights-connection-string' }
          ]
        }
      ]
      scale: { minReplicas: 0, maxReplicas: 1 }
    }
  }
}

resource deployUpdatesApi 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: api
  name: guid(api.id, deployPrincipalId, contributor)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', contributor)
    principalId: deployPrincipalId
    principalType: 'ServicePrincipal'
  }
}
resource deployUpdatesWorker 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: worker
  name: guid(worker.id, deployPrincipalId, contributor)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', contributor)
    principalId: deployPrincipalId
    principalType: 'ServicePrincipal'
  }
}
resource deployUpdatesMcp 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: mcp
  name: guid(mcp.id, deployPrincipalId, contributor)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', contributor)
    principalId: deployPrincipalId
    principalType: 'ServicePrincipal'
  }
}

output apiUrl string = 'https://${apiHost}'
output mcpUrl string = 'https://${mcpHost}'
