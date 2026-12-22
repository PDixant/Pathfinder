# 10. Docker, infrastructure code and CI/CD

Everything here is an example for the private `pathfinder-cloud` repository. Nothing was created, applied or paid for.

## 1. Environments

| | local | CI | staging | production |
|---|---|---|---|---|
| Runs on | Docker Compose | Compose services | Render, own project | Render, own project |
| Stripe | CLI forwarding, test key | recorded events | sandbox, test clocks | live |
| Identity | dev tenant | fake issuer | staging tenant | production tenant |
| Data | made up | made up | made up | real |
| Job boards | recorded fixtures | recorded fixtures | 20 live boards | full list |
| Who can deploy | anyone | nobody | merge to main | founder's approval |

Desktop users never need Docker. Production data never moves to another environment. Staging can be suspended between uses.

Compose on a virtual server was considered for production. It is cheaper but makes the founder responsible for system patches, database backups and failed disks, so it is the fallback only.

## 2. Example Compose file

```yaml
# EXAMPLE: pathfinder-cloud/infra/compose/compose.yaml
services:
  db:
    image: postgres:17        # pin by digest in the real file
    environment:
      POSTGRES_PASSWORD_FILE: /run/secrets/db_password
    secrets: [db_password]
    volumes: [db:/var/lib/postgresql/data]
    healthcheck: { test: ["CMD-SHELL", "pg_isready -U postgres"], interval: 5s, retries: 10 }
  migrate:
    build: ../..
    command: ["python", "-m", "app.migrate"]
    depends_on: { db: { condition: service_healthy } }
    env_file: local.env
  api:
    build: ../..
    command: ["python", "-m", "app.api"]
    ports: ["127.0.0.1:8080:8080"]
    env_file: local.env
    read_only: true
    tmpfs: [/tmp]
    depends_on: { migrate: { condition: service_completed_successfully } }
  worker:
    build: ../..
    command: ["python", "-m", "app.worker"]
    env_file: local.env
    read_only: true
    tmpfs: [/tmp]
    mem_limit: 512m
    depends_on: { migrate: { condition: service_completed_successfully } }
secrets:
  db_password: { file: ./secrets/db_password.txt }   # git-ignored
volumes: { db: {} }
```

```dockerfile
# EXAMPLE: one image for API, worker and migrations
FROM python:3.12-slim AS build
WORKDIR /src
COPY requirements.lock .
RUN pip wheel --require-hashes -r requirements.lock -w /wheels
FROM python:3.12-slim
RUN useradd --uid 10001 app
COPY --from=build /wheels /wheels
RUN pip install --no-index --no-deps /wheels/*.whl && rm -rf /wheels
COPY app /srv/app
USER 10001
WORKDIR /srv
CMD ["python", "-m", "app.api"]
```

One image is enough. The hosted reader uses plain requests, so there is no browser engine to ship. If a browser is ever needed, it becomes its own image and its own process. Images are pinned by digest, scanned, given a software bill of materials and signed in CI. No secret is ever a build argument.

## 3. Settings and secrets

| Name | Purpose | Secret | Owner |
|---|---|---|---|
| `APP_ENV`, `PUBLIC_URL`, `ADMIN_URL` | Which environment | no | infrastructure |
| `DATABASE_URL` (API), `WORKER_DATABASE_URL`, `MIGRATION_DATABASE_URL` | One per database role | yes | infrastructure |
| `SESSION_PEPPER` | Extra input for token hashes | yes | identity |
| `IDP_ISSUER`, `IDP_CLIENT_ID_DESKTOP`, `_WEB`, `_ADMIN` | Identity | no | identity |
| `IDP_WEB_CLIENT_SECRET` | Website sign-in only | yes | identity |
| `STRIPE_API_KEY` | Restricted key | yes | billing |
| `STRIPE_WEBHOOK_SECRET` | Event signatures; two allowed during rotation | yes | billing |
| `STRIPE_PRICE_PRO_MONTHLY`, `STRIPE_PRICE_PRO_PASS_90` | Price map | no | billing |
| `ORIGIN_SECRET` | Proves a request came through Cloudflare | yes | infrastructure |
| `BACKUP_KEY_ID`, `BACKUP_SECRET`, `BACKUP_PUBLIC_KEY` | Nightly dump: write only, encrypted to a key kept offline | first two yes | infrastructure |
| `AI_PROVIDER_KEY`, `AI_DAILY_CAP_USD` | M8 only | key yes | relay |
| `EMAIL_API_KEY` | Sending | yes | alerts |
| `ERROR_DSN` | Error reports | treat as yes | operations |

The app refuses to start in production with a test Stripe key, and anywhere else with a live one.

## 4. Infrastructure code

**Choice (ADR-14):** set staging up by hand once in M5 with a written checklist, then describe both environments in OpenTofu before production exists. With fewer than a dozen resources, writing code first would slow learning. Skipping it for good would make a rebuild guesswork.

OpenTofu or Terraform: both read the same files for this size of project. OpenTofu has an open-source license and encrypts state on the client side, which matters because state holds secrets (from general knowledge; confirm provider support for Render and Cloudflare first).

```text
infra/tofu/
  modules/{render-service,render-postgres,cloudflare-zone,storage-bucket,alerts}/
  envs/staging/{main.tf,versions.tf,backend.tf,.terraform.lock.hcl}
  envs/production/{...}
```

```hcl
# EXAMPLE: envs/production/main.tf, not applied
module "api" {
  source    = "../../modules/render-service"
  name      = "pathfinder-api"
  plan      = "starter"
  image     = var.image_digest
  instances = 1
  env       = { APP_ENV = "production", PUBLIC_URL = var.public_url }
  # secret values are set in the host's own store, never here
}

module "db" {
  source              = "../../modules/render-postgres"
  plan                = "basic_256mb"
  disk_gb             = 5
  allow_public_access = false
}
```

| Topic | Rule |
|---|---|
| State | One file per environment in a private bucket with versions, locking and encryption. Never in git, never a CI artifact |
| Bootstrap order | Bucket by hand; then DNS zone; database; services; alerts |
| By hand always | Vendor accounts, Stripe and identity settings, secret values, signing identities |
| CI access | Short-lived identity where the vendor supports it, otherwise a narrow token in a protected environment |
| Changes | Plan on every pull request, shown with secrets hidden; apply only after approval; destroy never runs in CI |
| Drift | Run a plan by hand each quarter |

## 5. Pipeline

```mermaid
flowchart LR
  PR[Pull request] --> C[Lint, types, unit, policy A01 to A15, API contract]
  C --> I[Integration with Postgres and recorded Stripe events]
  I --> S[Secrets, dependencies, licenses, image scan]
  S --> M[Merge]
  M --> B[Build once, sign, bill of materials]
  B --> ST[Staging: migrate, deploy, smoke test]
  ST --> G{Founder approves}
  G --> P[Production: backup, migrate, deploy same image]
  P --> V[Smoke test, watch 15 minutes]
  V -->|bad| R[Redeploy the previous image]
```

- Pull requests from forks get no secrets. The private repository has no forks, but the public one does.
- The public repository's current workflows stay as they are. New public jobs: an import test for the reader core and the contract test for `jobwatcher/cloud`.
- Third-party actions stay pinned to commits, as `.github/workflows/tests.yml` already does.
- Rolling back means the previous image. It works because every migration leaves the old version able to run.

## 6. Runbooks

| Task | Steps |
|---|---|
| Deploy | Read the diff and plan, approve, watch errors and event age for 15 minutes |
| Migrate | Add in release N, fill in batches, use in N+1, remove in N+2. Time it on a staging copy of made-up data at production size |
| Roll back | Redeploy the previous digest; do not reverse the migration; write down why |
| Restore | New empty database, latest dump, replay the deletion list, reconcile with Stripe, point the services, revoke all sessions if theft is possible |
| Rotate Stripe webhook secret | Add the new one, accept both, switch, remove the old after a day |
| Rotate any other key | Create, deploy, check, revoke. Twice a year and at once after a scare |
| Failed deploy | The old instance keeps serving; if a migration stopped halfway, fix forward |
