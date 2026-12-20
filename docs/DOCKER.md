# Run Benchmark with Docker

Docker builds a portable application image. Your uploaded files and database live in a separate
persistent volume. The image contains reusable code, CS Partners branding and fictional examples;
no operational configuration, databases, workbooks, reports or old native builds are included.

## Start the setup wizard

Install Docker Engine with Compose v2, or Docker Desktop. From the project directory:

```bash
docker compose up --build -d api
```

Open **http://127.0.0.1:8080/setup/**. The first build downloads public base images/dependencies;
it does not upload your project to a registry. Later starts reuse the local image:

```bash
docker compose up -d api
docker compose ps
```

Choose **Download fictional example ZIP** to try setup. Upload that ZIP directly without
unzipping it, preview, confirm and install. See [the setup wizard guide](SETUP_WIZARD.md).
The default container accepts fictional setup packages only. Do not import company data into an
AI-accessible development environment. Private operational hosting is a separate configuration.

Stop without deleting data:

```bash
umask 077
docker compose stop api
```

`docker compose down` removes containers/networks but keeps named volumes. **Do not add `-v`**
unless you deliberately intend to delete their data. There is no automatic database reset,
rebuild or migration at startup. The health check permits an empty first-run installation.

If port 8080 is occupied, select another loopback port before starting:

```bash
BENCHMARK_PORT=8090 docker compose up -d api
```

On PowerShell, set `$env:BENCHMARK_PORT="8090"` before the Compose command. Ports are bound to
127.0.0.1 on the host; the broad bind inside the container is necessary for port forwarding.

## Optional ready-made fictional demo

This uses its **own volume**, separate from the wizard installation:

```bash
docker compose --profile demo up --build -d demo
```

Open **http://127.0.0.1:8081/**. Fictional data is generated once on the first launch. Restarting
preserves the demo's changes and does not regenerate its database. Stop it with
`docker compose --profile demo stop demo`. An interrupted/unmarked demo initialization is refused
rather than overwritten; an administrator can review it or select a fresh demo volume.

## Where data lives

Compose manages `benchmark_benchmark-data` for `api` and `benchmark_benchmark-demo` for `demo`
(a different Compose project name changes that prefix). The container mounts its chosen volume
at `/var/lib/benchmark`:

```text
config/                  optional private external settings
data/benchmark.sqlite    initial database path; absent until explicitly supplied
data/setup/              wizard selection and restored workspace(s)
state/                   runtime lock and operator state
cache/                   temporary work
demo/                    fictional seeded workspace, demo service only
```

Uploaded ZIPs are temporary. Accepted configuration, archives, database and active selection are
preserved in the volume. Internal archive paths remain stable across machines because the mount
path stays `/var/lib/benchmark`. Moving raw databases to arbitrary other paths needs separate
archive-path validation; the backup/restore procedure below retains the container layout.

Do not mount the source checkout, your home directory, Docker socket, Google credentials, or a
real-data folder into the development container. The default configuration needs no host data
paths, `.env` file, database password or PostgreSQL service. Volume contents are not part of the
image, and source `.dockerignore` excludes local tools/builds/data from the build context.

## Offline backup (administrator task)

Run this in the private runtime environment for operational data. AI development should execute
these commands only against explicitly fictional volumes. Use a secure backup destination outside
the source checkout. The file contains databases/configuration/archives and must stay private.

Stop the service so there are no database or source-file writes:

```bash
docker compose stop api
docker compose run --rm --no-deps -T api backup > /absolute/private/backups/benchmark.tar.gz
docker compose start api
```

These redirection commands assume a POSIX shell or WSL. Older Windows PowerShell versions can
alter binary redirected output: use WSL or an administrator-provided binary-safe backup method.
Check the command's exit status before accepting the backup; a failed redirection can leave an
empty output file. Use a new filename to avoid overwriting an earlier backup.

The helper holds a volume lock and refuses backup while a cooperating Benchmark server uses
that volume. It archives config/data/state/demo, including SQLite journals if present, while
stopped. Cache and separately stored backups are omitted. Do not run other writers during backup.
Record and verify the archive's SHA-256 after transfer/download; test restoration to a new volume.

## Restore to a new, empty volume

Keep the original installation and backup. Use a **different project name** so existing data is
not replaced. Restore only your verified backups. Build the image first, then restore before starting the new service:

```bash
docker compose -p benchmark-restored build api
docker compose -p benchmark-restored run --rm --no-deps -T api restore < /absolute/private/backups/benchmark.tar.gz
BENCHMARK_PORT=8090 docker compose -p benchmark-restored up -d api
```

Open http://127.0.0.1:8090/ . The selected wizard installation and its source archives should
remain available. Verify goal revisions, NWEA aggregates, source downloads and reports before
retiring the original volume. Restoring refuses a nonempty volume, links, special files, unsafe
paths and archives above 8 GB expanded / 100,000 entries. A failed restore should be reviewed;
retry into a fresh empty volume rather than deleting or repairing existing data automatically.

For a `demo` backup, use the demo service/profile when backing up, restoring and starting. Keep
the same mode so the restored demo is selected. Never use a demo volume for operational hosting.

## Image/build controls

- Multi-stage build: Node compiles the dashboard; Python installs locked production dependencies.
  Runtime has no Node build tools, compilers, development environment or host database.
- Python 3.13 and Node 24 use explicit Debian Bookworm variants. pnpm and uv versions are fixed;
  package lockfiles are used. Base image tags can receive updates: review/rebuild before release
  and pin reviewed image digests for a deployment release.
- The filtered context is checked against the publication allowlist and SHA-256 manifest before
  dependencies/code are built. Added, changed or unapproved inputs cause a build failure until
  the reviewed source manifest is deliberately updated.
  After adding approved build inputs, regenerate the exact context rules with
  `python scripts/validate_container_source.py --root . --write-ignore`, review the diff, and
  refresh the publication checksums. The build itself never updates source manifests.
- The application runs as UID/GID 10001, one worker, with read-only container root, dropped Linux
  capabilities and a writable named runtime volume. Health uses local HTTP only.
- The server lock is inherited across exec, so SIGTERM reaches uvicorn directly and shutdown
  releases the lock. There is no automatic destructive volume cleanup.

## Transfer an image to another computer

To create a local transfer package without publishing to a registry:

```bash
python3 scripts/package_container.py --engine docker
```

On Fedora with rootless Podman, use `--engine podman`. The packager stages only reviewed source,
uses Docker image format, verifies the nonroot user and image health-check metadata, and writes
`dist/container/benchmark-image.tar.gz`, its checksum/platform receipt, a Compose file and
`START-HERE.md`. Existing package outputs are never overwritten; use a new `--output` directory
for another build. No image is pushed and no runtime volume is copied.

Transfer the entire `dist/container/` folder to a computer with Docker and Compose v2. Verify
the archive checksum against the receipt, then from that folder:

```bash
docker load -i benchmark-image.tar.gz
docker compose up --no-build --pull never -d api
```

The archive is for the CPU architecture listed in the receipt. Build from source on a different
architecture. Keep actual company backup files separate; they are never part of this package.

## Fedora / Podman

The Dockerfile is also an OCI build recipe. With a functioning rootless Podman installation:

```bash
podman build --format docker -t localhost/benchmark:local .
podman run -d --name benchmark-wizard --read-only --cap-drop=all --security-opt=no-new-privileges \
  --tmpfs /tmp:rw,nosuid,nodev,size=256m,mode=1777 \
  -p 127.0.0.1:8080:8000 -v benchmark-data:/var/lib/benchmark localhost/benchmark:local
```

`podman stop benchmark-wizard` preserves its named volume. To use the Compose commands, install
a compatible Compose provider and use `podman compose`. Do not use a privileged container or
disable host security to work around an engine setup problem. Named volumes avoid Fedora host
bind-mount ownership/SELinux labeling requirements; advanced host mounts require administrator review.

Optional PostgreSQL foundation infrastructure is preserved separately in
`docker-compose.foundation.yml`; the dashboard does not use it. It requires explicitly selected
local credentials and is not started by the default Compose command.

## Google Cloud comes later

See [the administrator's staff setup guide](STAFF_SETUP.md) for permissions, private settings and
the ordered path to hosting. Hosted mode verifies signed Google IAP identities and permits
management only for configured administrator subjects. Enabling operational uploads alone does
not configure staff access. Existing exported images must be rebuilt to include new source.

This does not deploy or publish an image. Before private hosting, select persistent storage and
staff access controls, configure the private Drive link, and enable operational setup only in that
private runtime. Container-local ephemeral storage is not a durable SQLite database. Do not use
multiple independent replicas against this file-based installation without a separate storage/
database design. Docker packaging alone does not establish staff authentication or AI isolation.
