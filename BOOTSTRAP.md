# Bootstrap — deploying Alek-Core from scratch

How to stand up Alek-Core locally and on GCP. Solo-developer setup; one live environment
(the `development_`-prefixed collections in the `us-production` Firestore database).

> **Secrets:** a credential lives only in GCP Secret Manager, never in `.env`: `make <target>` (or
> `python scripts/with_secrets.py -- <command>`) injects them into the process like Cloud Run does. `.env` (gitignored)
> holds config. Never commit real values. Start from [`.env.example`](.env.example).

---

## 1. Prerequisites

- **Python 3.11** (matches the Docker base image `python:3.11-slim-trixie`)
- **Node.js 18+** — only to run the render sandbox's engines locally (the main service renders DOCX/PDF through the sandbox)
- **gcloud CLI** authenticated against your GCP project (`gcloud auth login` +
  `gcloud auth application-default login`)
- A GCP project with: Firestore (named database `us-production`), Cloud Run, Cloud Tasks,
  Cloud Scheduler, Cloud Build enabled

Local runs use your own identity through Application Default Credentials, never a service-account key file: secrets come
from Secret Manager and stored secrets are encrypted with the real KMS key, both granted to the developer
(`decisions/secrets_at_rest_cipher_and_digest.md`). A user credential cannot sign, so a locally running app mints no
`/f/<token>` file links (`GcsMediaAdapter` refuses with "runtime service account email is unknown").

---

## 2. Local setup

```bash
git clone <repo> && cd alekbot-core

python3.11 -m venv venv
source venv/bin/activate
make install-dev          # prod deps + pytest/black/flake8/mypy

# Node deps (only needed to run the render sandbox engines locally; the main service needs none)
(cd docx_generator && npm install --omit=dev)
(cd pdf_generator  && npm install --omit=dev)   # downloads Chromium (~170 MB)

cp .env.example .env      # then fill in real values — see §3
```

Personal-data hooks (pre-commit + commit-msg, the denylist check of `scripts/pii_gate/`): `git config core.hooksPath .githooks`
and `git config pii.denylistFile <path to your private denylist>` (or export `PII_DENYLIST_FILE`). They then run any hook already
in `.git/hooks/` too; to keep your own hooks path instead, call `.githooks/pre-commit` and `.githooks/commit-msg "$1"` from your hooks.

---

## 3. Configure `.env`

Copy [`.env.example`](.env.example) and fill in the config. Minimum to boot locally:

- `GOOGLE_CLOUD_PROJECT`, `FIRESTORE_DATABASE=us-production` (leave `GOOGLE_APPLICATION_CREDENTIALS` unset, §1)
- Secrets (`GEMINI_API_KEY`, `SLACK_BOT_TOKEN`, `TELEGRAM_BOT_TOKEN`, ...) are **not** set here: sign in with
  `gcloud auth application-default login` and run through `python scripts/with_secrets.py -- <command>` (the `make`
  targets that need them already do). The launcher fetches the secrets of `cloudbuild-dev.yaml`'s `--set-secrets` lines.

The full annotated list (LLM providers, auth, Gmail/Tasks integrations, MCP, optional features)
is in `.env.example`.

---

## 4. Firestore indexes

Composite + vector indexes are defined in [`config/firestore.indexes.json`](config/firestore.indexes.json).

```bash
make deploy-indexes       # python scripts/infrastructure/deploy_firestore_indexes.py
```

Index builds are asynchronous — vector search returns errors until they finish (minutes).

`deploy_firestore_indexes.py` skips vector entries. The drive index's vector indexes are created by
`scripts/infrastructure/create_drive_vector_indexes.sh` (see `docs/07_deployment/README.md` → Firestore indexes).
Both take the project id explicitly: `.env` holds `GOOGLE_CLOUD_PROJECT`, not `PROJECT_ID`, so pass
`PROJECT_ID=<PROJECT_ID>` to the make target and the script. The database is explicit too: the make target passes
`FIRESTORE_DATABASE` from `.env`; the vector-index scripts refuse to run without `FIRESTORE_DATABASE` in the environment.

---

## 5. Test & lint

```bash
make ci                   # the CI gate (lint + typecheck + unit suite with slow tests + coverage gates); run `make check` before every commit
make test                 # full suite
```

There is no local run mode: several capabilities (Cloud Tasks, schedulers, GCS, Cloud Run
Jobs) need the cloud environment.

---

## 6. Deploy to Cloud Run

Single live environment; deploy is manual by choice (see
[`docs/04_solution_strategy/decisions/ci_present_cd_deliberately_absent.md`](docs/04_solution_strategy/decisions/ci_present_cd_deliberately_absent.md)).

```bash
make deploy               # build + deploy alek-bot-dev (cloudbuild-dev.yaml)
```

Cloud Scheduler jobs (consolidation watchdog, daily email review, reminder firing,
subscription renewal, billing summary) are documented in
[`docs/07_deployment/SCHEDULERS.md`](docs/07_deployment/SCHEDULERS.md). Keep-alive setup:
[`docs/07_deployment/SCHEDULERS.md` § Keep-alives](docs/07_deployment/SCHEDULERS.md#keep-alives).

The other deploy units (relay, indexer, sandbox, research job), the one-time project setup they need (secrets,
TTL policies, Twilio) and the two-pass first deploys of their URLs:
[`docs/07_deployment/README.md`](docs/07_deployment/README.md).

---

## 7. Verify

```bash
curl -s "$SERVICE_URL_DEV/health"          # → ok
make logs                                  # recent Cloud Run logs
```

Send a message to the connected Slack/Telegram channel; confirm a reply and, after the
consolidation window, that new facts appear in `development_domain_facts_v2`.

---

See [`docs/07_deployment/`](docs/07_deployment/) for schedulers, logging, and cost notes,
and [`docs/08_concepts/DATABASE_SCHEMA.md`](docs/08_concepts/DATABASE_SCHEMA.md) for the
collection/index reference.
