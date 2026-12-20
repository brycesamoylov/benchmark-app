# Administrator guide: from local testing to staff access

This guide contains reusable instructions and fictional placeholders only. Do not put real
accounts, cloud identifiers, credentials, databases, or company configuration in this checkout.
All coworkers use company-managed Google Workspace accounts. You are the administrator.

## What you have now

Benchmark runs locally in Docker with fictional data. Staff-access code supports two roles:

- **Administrator:** install the initial package, import data, edit/publish goals, remove imports,
  and view/download reports.
- **Viewer:** view the shared portfolio and download aggregate reports. No imports, goal drafts,
  edits, deletions, or source-archive administration.

Viewers share the same portfolio. School-by-school access separation is not implemented.
Hosting is not deployed. Local fictional identities are not real Google sign-in. Passing local
tests does not establish that cloud networking, Workspace policies or hosted permissions work.

## 1. Finish local fictional testing — no cloud account needed yet

Keep this development installation fictional-only. Use the fictional ZIP to check dashboards,
authorizer/MICIP goals, imports, reports and persistence after restart.

Follow the updated image package's own `START-HERE.md`. Earlier exported images do not acquire
new source changes automatically. Preserve the runtime volume when recreating a container.

To preview viewer access, create `viewer-test.yml` in a separate fictional test folder:

```yaml
services:
  api:
    environment:
      LOCAL_ADMIN_ENABLED: "false"
```

From the folder containing the transfer package's `docker-compose.yml`, run the following.
Replace `/absolute/path/to/viewer-test.yml` with your file's actual path:

```bash
sudo docker compose -f docker-compose.yml -f /absolute/path/to/viewer-test.yml up --no-build --pull never -d api
```

Refresh the browser. It should show **Viewer**. Setup and Manage Goals disappear; assessment
import tabs are hidden. Results/reports remain available. The backend also rejects write requests.
This changes the whole local test installation, not separate user accounts. It is a preview.

Return to local administrator access with the base file alone, retaining the same folder/project:

```bash
sudo docker compose -f docker-compose.yml up --no-build --pull never -d api
```

Never add `down -v`. If the interface is unchanged, confirm you loaded the updated image first.

## 2. Prepare these decisions privately — you and company IT

1. Approximate staff count and how many people will use Benchmark simultaneously.
2. A company-controlled website address, such as `benchmark.example.invalid` (fictional here).
3. An approved Google Workspace group for staff who can open Benchmark.
4. Yourself and a backup administrator; everyone else starts as a viewer.
5. Hosting region, backup retention and an acceptable monthly cost.

Company IT may need to create the Google group, change domain DNS records and approve billing.
Do not paste real account rosters, credentials, or company data into AI tools.

## 3. Create the company-owned Google Cloud project — you, in your browser

Check trial eligibility before signup. Review the cost of the VM, data disk, HTTPS load balancer,
image storage, backups and networking before creating resources. A budget alert is a notification,
not a hard spending cap. Do not upgrade a trial to paid billing without accepting ongoing charges.
The complete setup is not assumed permanently free. Exact console steps, sizing and the estimate
are the next deployment deliverable after the decisions in step 2. This guide creates nothing.

## 4. Deploy with fictional data first — private administrator-operated setup

The proposed first host is one Linux Compute Engine VM running one Benchmark container, with a
separate durable data disk mapped into the container at `/var/lib/benchmark`. Retain that disk
when replacing the container/VM. Do not run independently scaled replicas against this SQLite
installation. Configure an HTTPS load balancer and Google Identity-Aware Proxy (IAP); grant IAP
website access only to the approved staff group and prevent direct backend access around IAP.

The local Compose file binds to loopback. A reviewed production proxy/network configuration must
connect it to the load balancer; simply opening the Docker port to the internet is insufficient.
The application verifies Google's signed identity assertion, including signature, algorithm,
issuer, audience, timestamps and subject. Plain identity/role headers never grant access.
Public signing-key retrieval sends no database records, uploaded files or assertion tokens.

Set these **outside the checkout**, in trusted server environment settings:

```dotenv
APP_ENV=production
BENCHMARK_ACCESS_MODE=iap
BENCHMARK_PUBLIC_ORIGIN=https://benchmark.example.invalid
BENCHMARK_IAP_AUDIENCE=/projects/PROJECT_NUMBER/global/backendServices/BACKEND_SERVICE_ID
BENCHMARK_ADMIN_SUBJECTS=
LOCAL_ADMIN_ENABLED=true
SETUP_ALLOW_OPERATIONAL=false
```

Values above are placeholders. Get the audience from IAP's **Signed Header JWT Audience**; do
not substitute an OAuth client ID. The public origin is the exact HTTPS address without a path
or trailing slash. Production refuses local access mode. Incomplete hosted settings fail rather
than silently allowing local access. With no administrator subjects configured, everyone who
passes IAP is a viewer. Only the data-free `/health` response is public.

## 5. Give yourself administrator access — you, privately

1. Sign in to the IAP-protected website with your company Google account.
2. In that browser, open `https://YOUR-WEBSITE/api/access/me`.
3. Read your `subject` privately. It is the verified account identifier, not a password and not
   a value to put in the source repository or an AI conversation.
4. Set `BENCHMARK_ADMIN_SUBJECTS` on the server to that exact subject. Separate approved backup
   administrator subjects with commas. Do not use email addresses in this setting.
5. Recreate/restart the container with the updated environment and the same runtime volume.
6. Refresh and confirm **Administrator**. A coworker's account should show **Viewer**.

The IAP staff group controls who can enter; the subject list controls who can administer.
`LOCAL_ADMIN_ENABLED=false` additionally disables management for everybody. Access removal is
a private administrator task; test the effect of existing sessions/short-lived assertions.
Hosted browser write requests must carry the exact configured website origin.

## 6. Verify hosting before importing company data — you and a pilot coworker

- Your administrator account can install the fictional ZIP, import updates and manage goals.
- Your coworker can view results/download reports but cannot edit, import or delete.
- An account outside the staff group is denied. Direct backend requests cannot bypass identity checks.
- HTTPS and same-origin ZIP upload work; all normal screens and reports are usable.
- Restarting retains the selected installation and source-archive references.
- A stopped-service backup restores successfully into a separate empty installation.
- Concurrent viewing plus administrator imports behave acceptably for the expected staff count.

These cloud checks remain necessary after offline automated tests pass.

## 7. Establish the AI boundary before real data arrives — you

Operational storage, settings, credentials, backups, private logs and staff sessions must remain
outside AI access. A different folder or Docker volume alone does not enforce this boundary.
Do not connect AI Drive/cloud/browser/terminal tools to the operational environment. You or IT
execute private administrative steps. AI development uses fictional reproductions and must not
inspect production records, screenshots, reports, or private logs for troubleshooting.

## 8. Import the real backup once — you, in the private website

After all preceding checks, select a separate fresh operational volume. Preserve the fictional
test installation separately and keep a verified copy of the original company Drive backup.
Enable `SETUP_ALLOW_OPERATIONAL=true` only in the private production environment. Keep verified
Google identity and administrator checks enabled. Download the approved package from Drive,
upload the ZIP to Setup & Import, preview, confirm and install. Version one uses manual
download/upload; Benchmark needs no direct access to your Drive.

Privately compare familiar results/goals with expected results. Do not reset or overwrite an
existing database or approve unexpected schema/data changes without backup and review. Preserve
the original package if validation fails; use a fictional reproduction for AI troubleshooting.

Data/configuration stay in persistent server storage. Coworkers open the website without any
upload. Import later assessment updates through their individual screens, not repeated initial
setup. Company settings/evaluations never belong in application images or source releases.

## 9. Back up, pilot, then invite the team

Schedule application-consistent backups to restricted company storage with agreed retention.
The current helper requires stopping the service, backing up, verifying, and restarting; plan
that maintenance window. Durable disks are not a complete backup strategy. Test recovery into
a different volume and keep backups outside the application disk.

Start with a pilot group, then invite the remaining approved staff. Keep a runbook for imports,
access changes, OS/image updates and rollback. Back up before upgrades that may affect stored
data; an older image may not be compatible with a database changed by a newer release.

## References

- [Google IAP setup](https://docs.cloud.google.com/iap/docs/enabling-compute-howto)
- [Verify signed identity](https://docs.cloud.google.com/iap/docs/signed-headers-howto)
- [Durable disks](https://docs.cloud.google.com/compute/docs/disks/persistent-disks)
- [Trial terms](https://docs.cloud.google.com/free/docs/free-cloud-features)
- [Cost calculator](https://cloud.google.com/products/calculator)
- [Docker operations and backups](DOCKER.md), [setup wizard](SETUP_WIZARD.md)
