// The M10 budget alert, on this resource group only (ADR-006). The subscription's own budget,
// made in the portal, is left alone.
@description('Where the alerts go. Not committed: make deploy reads REDLINE_BUDGET_EMAIL.')
param contactEmail string

@description('Monthly, in the subscription billing currency (INR).')
param amount int = 2000

@description('First day of a month. Azure refuses to move it once the budget exists.')
param startDate string = '2026-12-01'

var thresholds = [50, 80, 100]

resource budget 'Microsoft.Consumption/budgets@2023-05-01' = {
  name: 'redline-budget'
  properties: {
    category: 'Cost'
    amount: amount
    timeGrain: 'Monthly'
    timePeriod: {
      startDate: startDate
      endDate: '2028-11-30'
    }
    notifications: toObject(thresholds, percent => 'actual_GreaterThan_${percent}_Percent', percent => {
      enabled: true
      operator: 'GreaterThan'
      threshold: percent
      thresholdType: 'Actual'
      contactEmails: [contactEmail]
    })
  }
}
