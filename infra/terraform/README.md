# Intelzo infrastructure — Terraform (AWS EC2 + S3 + RDS)

**Status: prepared, not applied.** This repo runs entirely self-hosted
today (`Backend/api/docker-compose.yml`'s local Postgres/Redis, bare
`uv run`/`npm run` processes — see `HANDOVER.md`). This directory is the
infrastructure-as-code for a future AWS deployment, built per an explicit
user decision to keep running locally *and* have Terraform ready to apply
whenever it's actually time — no AWS account or credentials exist in the
development environment this was written in, and nothing here has been
`terraform apply`'d. `.github/workflows/terraform-ci.yml` only runs
`fmt`/`validate` (no credentials needed for that); it never touches a real
account either.

## Why EC2 + S3 + RDS, not EKS

`document/Phases/00-architecture-overview.md` and
`document/Phases/phase-6-observability-security-and-scale.md` were
originally written around EKS. That was superseded by an explicit,
later decision (recorded in `HANDOVER.md`): plain EC2 instances instead of
Kubernetes — materially simpler to operate for this stack's actual scale,
with nothing in the current codebase depending on Kubernetes anyway (no
Helm charts, no K8s manifests existed before this).

## Layout

```
infra/terraform/
├── modules/
│   ├── network/         VPC, public+private subnets, NAT, security groups
│   ├── database/         RDS Postgres (Multi-AZ toggle per environment)
│   ├── object_storage/   S3 bucket (recordings/ + tts-cache/ prefixes, lifecycle rules)
│   ├── iam/              EC2 instance roles (S3, ECR pull, Secrets Manager read, SSM)
│   └── compute/          App EC2 instance + AI/agent worker Auto Scaling Group + ECR repos
└── environments/
    ├── dev/    single-AZ RDS, 1-3 agent workers
    ├── stage/  same shape as prod, single-AZ RDS to save cost
    └── prod/   Multi-AZ RDS, 2-10 agent workers, one NAT per AZ
```

Each environment is an independent root module (not Terraform workspaces)
— `terraform init`/`plan`/`apply` inside `environments/<env>/`. State is
local by default; switch to an S3 backend (add a `backend "s3" {}` block to
that environment's `main.tf`) before more than one person needs to run
these.

## Verifying without an AWS account

`terraform fmt -check -recursive .` and, per environment,
`terraform init -backend=false && terraform validate` need only the
Terraform CLI itself — no AWS account/credentials — and are exactly what
`.github/workflows/terraform-ci.yml` runs. On Windows without Terraform
already on PATH: `winget install --id Hashicorp.Terraform -e`, then a new
shell picks it up. All three environments validate clean as of this
writing.

## Prerequisites (once you're ready to actually apply)

1. An AWS account — **a genuinely separate one for prod**, matching
   `document/Phases/phase-6-observability-security-and-scale.md` §2's
   original guidance (that part of the doc wasn't about EKS specifically).
2. Terraform >= 1.5, AWS credentials configured (`aws configure` / SSO /
   whatever your org uses) with permission to create VPCs, EC2, RDS, S3,
   IAM, ECR.
3. Create the app-secrets blob for that environment *before* running
   `terraform apply` (Terraform reads its ARN as an input, never its
   contents):

   ```bash
   aws secretsmanager create-secret --name intelzo-dev-app-secrets --secret-string '{
     "jwt_secret": "...", "service_token": "...", "sarvam_api_key": "...",
     "plivo_auth_id": "...", "plivo_auth_token": "...",
     "credentials_encryption_key": "...",
     "livekit_api_key": "...", "livekit_api_secret": "..."
   }'
   ```

   The RDS master password is handled differently — `manage_master_user_password = true`
   (the `database` module) means AWS creates and manages that secret itself;
   nothing to pre-create there.

4. Copy `environments/<env>/terraform.tfvars.example` to `terraform.tfvars`
   (gitignored) and fill in `app_secrets_arn` at minimum.

## Apply

```bash
cd infra/terraform/environments/dev
terraform init
terraform plan
terraform apply
```

## Deploy application code (separate from `terraform apply`)

Terraform provisions the ECR repositories and the EC2 instances/ASG that
pull from them — it does not build or push images. That's a normal
CI/CD step, not built this phase (no CI/CD pipeline exists in this repo
today beyond `.github/workflows/backend-ci.yml`'s test runner):

```bash
# From the repo root:
aws ecr get-login-password --region ap-south-1 | docker login --username AWS --password-stdin <account-id>.dkr.ecr.ap-south-1.amazonaws.com

docker build -f Backend/api/Dockerfile -t <account-id>.dkr.ecr.ap-south-1.amazonaws.com/intelzo-dev-backend-api:latest .
docker build -t <account-id>.dkr.ecr.ap-south-1.amazonaws.com/intelzo-dev-portal:latest UI/portal
docker build -t <account-id>.dkr.ecr.ap-south-1.amazonaws.com/intelzo-dev-telephony-gateway:latest AI/services/telephony-gateway
docker build -t <account-id>.dkr.ecr.ap-south-1.amazonaws.com/intelzo-dev-agent:latest AI/agent

docker push <account-id>.dkr.ecr.ap-south-1.amazonaws.com/intelzo-dev-backend-api:latest
# ...same for portal/telephony-gateway/agent
```

The app EC2 instance's `docker-compose.yml` (rendered from
`modules/compute/templates/app_user_data.sh.tftpl` at boot — there's no
separate `docker-compose.prod.yml` file checked into the repo; the
template *is* the single source of truth, to avoid two copies drifting out
of sync) pulls `:latest` on first boot and runs Alembic migrations once,
automatically. **After pushing a new image, redeploy by terminating the
instance** (the ASG replaces agent workers on its own; the single app
instance needs a manual `aws ec2 terminate-instances` + Terraform
re-creating it, or a `terraform taint`/replace — no rolling-deploy
mechanism exists for the single app instance yet, a real gap for anything
beyond dev).

## Backend/api's Dockerfile needs the repo root as build context

Unlike the other three, `Backend/api/Dockerfile` declares editable path
dependencies on `packages/schemas` and `packages/flow-engine`
(`Backend/api/pyproject.toml`'s `[tool.uv.sources]`) — those have to be
inside the Docker build context to be copied in, so it's built with
`-f Backend/api/Dockerfile .` from the repo root, not
`docker build Backend/api`. The Dockerfile's own header comment repeats
this.

## What's deliberately NOT built this pass

Matching this project's established "honest scope, not silent gaps"
convention (see any phase doc's status note):

- **No `terraform apply` has ever been run** — no AWS account exists in
  the environment this was written in.
- **No domain/TLS** (Route53, ACM, a load balancer) — the app instance is
  reachable by IP only (`http://`, not `https://`); telephony-gateway's
  `public_base_url` and the portal's cookie-based auth both really want a
  real domain + TLS before this is production-usable, not just
  Terraform-applyable. Adding an ALB + ACM cert is the natural next step
  once a domain is chosen.
- **No WAF, no CloudWatch alarms → SNS, no AWS Budgets/cost anomaly
  detection** — phase-6 doc §3/§4/§5 all call for these; none are wired up.
  Observability today is `infra/observability/` (self-hosted Prometheus/
  Grafana/Tempo, see that directory), which works identically whether the
  app runs locally or on this EC2 setup.
- **No rolling deploy for the single app instance** (see above).
- **No custom CloudWatch metric for agent-worker autoscaling** — the ASG
  scales on CPU (`aws_autoscaling_policy.agent_cpu`) as a first pass;
  phase-6 doc §5's real ask ("HPA on active-jobs-per-worker") needs the
  agent to publish that metric itself, not built.
- **`app_user`/`service_user` DB passwords are still the hardcoded dev
  defaults** baked into Alembic's initial migration
  (`Backend/api/alembic/versions/b95a305d3ca1_initial_schema_with_rls.py`)
  — real deployment should change these; flagged explicitly in
  `modules/compute/templates/app_user_data.sh.tftpl`'s own comment rather
  than silently shipped.
- **ElastiCache Redis was considered and deliberately not added** — Redis
  runs self-hosted in a container on the app EC2 instance instead, since
  the user's ask was specifically EC2 + S3 + RDS. Swapping to ElastiCache
  later is just changing `REDIS_URL` in the rendered `.env` — no code
  change.

See `document/Runbooks/` for the operational runbooks (secret rotation,
RDS failover, provider outage, tenant offboarding) that assume this
infrastructure exists.
