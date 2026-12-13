// Non-secret settings of the deployment. Secrets are Key Vault references (main.bicep).
// Model lines mirror .env.example; change both when a deployment changes.
using 'main.bicep'

param deployerObjectId = readEnvironmentVariable('REDLINE_DEPLOYER_ID', '')
param budgetEmail = readEnvironmentVariable('REDLINE_BUDGET_EMAIL', '')
param deployApps = bool(readEnvironmentVariable('REDLINE_DEPLOY_APPS', 'false'))
param apiImage = readEnvironmentVariable('REDLINE_API_IMAGE', '')
param mcpImage = readEnvironmentVariable('REDLINE_MCP_IMAGE', '')

// Public IDs, not secrets: gh api repos/mohitjain0824/redline/actions/oidc/customization/sub
param githubSubjectPrefix = 'repo:mohitjain0824@83834643/redline@1492391368'

param postgresLocation = 'centralus'

param foundryName = 'mj-redline-resource'
param docintelName = 'mj-redline-docintel'
param searchName = 'mj-redline-search'
param appInsightsName = 'mj-redline-resource-appinsights'
param logAnalyticsName = 'mj-redline-resource-logs'

param appSettings = {
  MODEL_MAIN: 'mistral-large-3'
  MODEL_CHEAP: 'gpt-oss-120b'
  MODEL_EMBED: 'cohere-embed-v5-pro'
  MODEL_CHEAP_REASONING_EFFORT: 'low'
  MODEL_FALLBACK: 'gpt-oss-120b'
  MODEL_FALLBACK_REASONING_EFFORT: 'low'
  MODEL_FALLBACK_PRICE_IN_PER_MTOK: '0.15'
  MODEL_FALLBACK_PRICE_OUT_PER_MTOK: '0.60'
  EMBED_API: 'cohere'
  EMBED_DIMENSIONS: '2048'
  MODEL_MAIN_PRICE_IN_PER_MTOK: '0.50'
  MODEL_MAIN_PRICE_OUT_PER_MTOK: '1.50'
  MODEL_CHEAP_PRICE_IN_PER_MTOK: '0.15'
  MODEL_CHEAP_PRICE_OUT_PER_MTOK: '0.60'
  MODEL_EMBED_PRICE_IN_PER_MTOK: '0.12'
  MODEL_MAIN_RPM: '20'
  MODEL_EMBED_RPM: '20'
  SEARCH_INDEX: 'playbook-rules'
  AUTH_MODE: 'demo'
}
