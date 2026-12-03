# Azure deployment notes

`main.bicep` describes the target shape: a Container Apps environment with an `api` app, a `worker` app running `python -m app.runtime.supervisor`, Azure Database for PostgreSQL Flexible Server, and a managed identity for database access.

**Status:** not deployed and not validated with `az bicep build` in this environment. Azure was not reachable, so no live Azure call was made. Secrets are not in the template; keys come from Key Vault references or deployment parameters.
