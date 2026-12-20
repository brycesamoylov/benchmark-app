# Reviewed publication copy and fresh history (later approval required)

The explicit inclusion list is publication/allowlist.txt. SHA256.json pins the reviewed bytes.
Excluded operational paths and original documents needing manual review are listed in
publication/classification.json. The original project, databases, local runtime, existing .git,
branches, tags, remotes, reflogs and historical workbooks are never used as copy inputs.

After reviewing changes and updating the approved manifests deliberately, stage into a NEW directory:

```bash
python scripts/validate_publication.py --stage /absolute/new/reviewed-publishing-copy
python /absolute/new/reviewed-publishing-copy/scripts/validate_publication.py --strict
```

The stager copies exactly the named current source files, refuses overwrite/path traversal/symlinks,
and rejects operational databases, workbooks, source data directories, credentials files, previews,
generated archives and Git metadata. A filename called sample or demo is not evidence of safety.
Schema definitions and fictional fixtures must also receive manual content review. Pattern scans
cannot prove that arbitrary data is aggregate or safe; review school identities, embedded values,
free text, credentials and source provenance before approval. No FERPA compliance claim is made.

Run all Python/frontend tests, build, synthetic startup/browser/API/import/report checks, missing
configuration and group-size checks before approving the first push. Inspect the exact staged
allowlist and binary branding assets manually. Verify no original-machine paths or real evaluation
assertions remain. Generated assets are never added to the source allowlist.

Only AFTER separate approval, outside the old project:

1. Keep the original repository/history and runtime as a local backup. Do not delete or rewrite it.
2. Validate the new publishing copy BEFORE Git initialization; there must be no .git in it.
3. Run git init in that copy. Stage only the parsed allowlist entries using the example below;
   do not pass the raw allowlist to Git because its comment header is not a filename.
   Review git diff --cached --stat and every staged path. Create one initial commit.
4. Check git rev-list --all --count is 1, git rev-list --parents -n 1 HEAD has no parent, and
   git for-each-ref has no inherited tags/remotes. Review git fsck output for unexpected objects.
5. Create a NEW PRIVATE GitHub repository separately, without importing the old repository.
   Configure that new remote only after verifying visibility and the staged content, then push
   only the new initial branch. Do not use clone, mirror, bundle, worktree, fetch or copied .git
   to obtain the publishing source.
6. Validate a fresh checkout of the new private repository using only synthetic configuration.

After the separately approved git init, run this from the new publishing copy to stage the parsed
entries. This is a future migration instruction, not a command executed during preparation:

```bash
python - <<'PYTHON'
from pathlib import Path
import os
import subprocess
from scripts.validate_publication import read_allowlist

paths = read_allowlist(Path.cwd())
pathspec = b"\0".join(os.fsencode(path) for path in paths) + b"\0"
subprocess.run(
    ["git", "--literal-pathspecs", "add", "--pathspec-from-file=-", "--pathspec-file-nul"],
    input=pathspec,
    check=True,
)
PYTHON
```

The parser omits blank/comment lines; NUL delimiters preserve spaces in filenames, and literal
pathspecs prevent wildcard expansion. This step stages files only after separate Git approval.

None of these Git/GitHub creation or publication steps is part of the implementation task. The old
repository and any clones, forks, backups, releases or build artifacts retain previous exposure
and retention independently of a fresh repository. Cleaning or deleting them needs separate review.

The Docker build uses an explicit build-context allowlist and source COPY list. Build and smoke-test
the fictional demo from a fresh checkout before transferring an image to another machine.
[Docker setup and verification](DOCKER.md)
