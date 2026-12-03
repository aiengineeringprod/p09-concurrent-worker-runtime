// Target shape for P09 on Azure. Not validated in this environment; review before use.
@description('Short name used for resource names')
param prefix string = 'p09'
param location string = resourceGroup().location
@description('Container image for the API and worker (same image, different command)')
param image string
@secure()
param databaseAdminPassword string

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${prefix}-logs'
  location: location
  properties: { sku: { name: 'PerGB2018' }, retentionInDays: 30 }
}

resource env 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${prefix}-env'
  location: location
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: { customerId: logs.properties.customerId, sharedKey: logs.listKeys().primarySharedKey }
    }
  }
}

resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: '${prefix}-pg'
  location: location
  sku: { name: 'Standard_B1ms', tier: 'Burstable' }
  properties: {
    version: '16'
    administratorLogin: 'p09admin'
    administratorLoginPassword: databaseAdminPassword
    storage: { storageSizeGB: 32 }
  }
}

resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-api'
  location: location
  identity: { type: 'SystemAssigned' }
  properties: {
    managedEnvironmentId: env.id
    configuration: { ingress: { external: true, targetPort: 8000 } }
    template: {
      containers: [ { name: 'api', image: image, command: ['uvicorn', 'app.main:app', '--host', '0.0.0.0', '--port', '8000'] } ]
      scale: { minReplicas: 1, maxReplicas: 3 }
    }
  }
}

resource worker 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-worker'
  location: location
  identity: { type: 'SystemAssigned' }
  properties: {
    managedEnvironmentId: env.id
    configuration: {}
    template: {
      containers: [ { name: 'worker', image: image, command: ['python', '-m', 'app.runtime.supervisor'] } ]
      scale: { minReplicas: 1, maxReplicas: 4 }
    }
  }
}

output apiFqdn string = api.properties.configuration.ingress.fqdn
