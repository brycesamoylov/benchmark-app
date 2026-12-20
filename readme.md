# Benchmark

**Container quick start:** `docker compose up --build -d api`, then open
http://127.0.0.1:8080/setup/ . Default setup is fictional-only; no host paths or database
credentials are needed. See [Docker setup, persistence and backups](docs/DOCKER.md).

For private staff hosting, follow the [administrator's step-by-step guide](docs/STAFF_SETUP.md).
Development stays fictional-only. Hosted administrator/viewer access uses verified Google IAP
identities; cloud deployment and real-data imports are separate administrator-operated steps.

A local aggregate educational assessment reporting application developed for CS Partners.
FastAPI serves a statically exported Next.js dashboard. SQLite stores imported aggregate facts,
import history, and published/draft goal revisions. The optional PostgreSQL foundation remains
available separately.

## Continue development from a laptop

### 1. Publish the source once

1. From the current source checkout, use `publication/allowlist.txt` to make a new publishing
   copy. Validate the copy before initializing Git. The publication guide has the exact checks
   and staging commands. [Publication guide](docs/PUBLICATION.md)
2. After approving the reviewed files, initialize fresh Git history on `main` in the publishing
   copy and make the first commit. Create an empty **private** GitHub repository under your
   approved GitHub organization or account. Add that repository as `origin` and push `main`.
   [GitHub's first-push instructions](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github)
3. Keep operational datasets, databases, backups, and cloud credentials outside both the
   repository and the laptop's Codex workspace.

### 2. Clone and run the fictional demo on the laptop

Install Git, GitHub CLI, and Docker with Compose. Run these commands in your terminal. Replace
`YOUR-ORG/benchmark` with the owner and name of your private GitHub repository. If the repository
has a different name, use that name in the `cd` command too.

```bash
gh auth login
gh repo clone YOUR-ORG/benchmark
cd benchmark
docker compose --profile demo up --build -d demo
```

Open the cloned folder in Codex. The demo generates fictional data in its own Docker volume. To
pick up changes you pushed from your other computer, run `git pull --ff-only` on the same branch,
then rerun the Compose command to rebuild the demo. [Open the local demo](http://127.0.0.1:8081/) · [Docker guide](docs/DOCKER.md)

### 3. Resume work on the existing Google Cloud pilot

From your laptop's browser, sign in to the Google Cloud console with your company account and
select the existing Benchmark project. Go to **Compute Engine → VM instances** and click **SSH**
beside the existing Benchmark VM. Use the signed-in browser for cloud administration, including
HTTPS and Identity-Aware Proxy (IAP) setup. [Google's browser SSH guide](https://docs.cloud.google.com/compute/docs/connect/ssh-using-iap) · [Benchmark staff setup](docs/STAFF_SETUP.md)

Pushing code to GitHub syncs source between computers. To update the pilot, build and deploy the
tested image in a separate step and keep the VM's persistent data disk mounted.

## Source and data

The source repository contains reusable application code, configuration schemas, and entirely
fictional development fixtures. Public source workbooks, school membership, goal catalogs,
evidence mappings, operational databases, exports, logs, and archives belong in explicitly
selected external local directories.

Start with [synthetic setup](docs/SETUP.md). See [external configuration](docs/EXTERNAL_CONFIGURATION.md),
[publication validation](docs/PUBLICATION.md), and [calculation preservation](docs/VALIDATION.md).

No existing database is moved or initialized automatically. No synthetic data or thresholds are
loaded into an operational environment implicitly. Benchmark accepts reviewed aggregate sources
and Schema 1.1 aggregate NWEA JSON; student-level records belong outside this application.

CS Partners branding assets are retained for this project. Their presence does not grant third
parties permission to use the branding.
