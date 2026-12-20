"""Produce an independently fictional ZIP matching the shared-folder layout."""

import json
import csv
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from packages.setup.service import CONFIG_FILES, FOLDERS


def build_example(destination: Path):
    workspace = destination / "generated"
    env = {k: os.environ[k] for k in ("PATH", "LANG", "LC_ALL", "TZ", "SYSTEMROOT", "WINDIR", "TEMP", "TMPDIR")
           if k in os.environ}
    env.update(PYTHONDONTWRITEBYTECODE="1", APP_ENV="development", SETUP_ALLOW_OPERATIONAL="false")
    # A separate process prevents the development generator's temporary environment
    # from affecting any concurrent staff request in the running application.
    subprocess.run([sys.executable, "-m", "packages.development.synthetic", "--workspace", str(workspace)],
                   env=env, check=True, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    bundle = destination / "Benchmark setup"
    bundle.mkdir()
    config = workspace / "config"
    for original, relative in CONFIG_FILES.items():
        shutil.copyfile(config / relative, bundle / original)
    shutil.copyfile(workspace / "data/data/benchmark.sqlite", bundle / "benchmark.sqlite")
    (bundle / "synthetic-package.json").write_text(json.dumps({"synthetic": True}))
    source = workspace / "data/sources/synthetic-k12.csv"
    for name in FOLDERS:
        folder = bundle / name
        folder.mkdir()
        if name in {"01-core-k12", "07-mi-school-data"}:
            shutil.copyfile(source, folder / "synthetic-aggregate.csv")
        elif name in {"04-assessment-trends", "05-assessment-trends", "06-assessment-trends"}:
            with source.open(newline="") as original, (folder / "synthetic-statewide.csv").open("w", newline="") as output:
                reader = csv.DictReader(original)
                writer = csv.DictWriter(output, fieldnames=reader.fieldnames)
                writer.writeheader()
                writer.writerows(row for row in reader if row["School Year"] == "2024-25")
    from openpyxl import Workbook
    book = Workbook()
    sheet = book.active
    sheet.append(["School", "School Year", "M-STEP Math %", "M-STEP ELA %",
                  "SAT Math %", "SAT ELA %", "PSAT Math %", "PSAT ELA %"])
    with (config / "portfolio.csv").open(newline="") as stream:
        names = dict.fromkeys(row["portfolio_school_name"] for row in csv.DictReader(stream))
    for index, name in enumerate(names):
        sheet.append([name, "2024-25", 35 + index * 7, 43 + index * 5, None, None, None, None])
    book.save(bundle / "03-assessment-trends-mstep/synthetic-mstep.xlsx")
    book.close()
    for index, path in enumerate(sorted((workspace / "data/sources/school-index-sources").rglob("*.xlsx"))):
        shutil.copyfile(path, bundle / "02-school-index" / f"synthetic-index-{index + 1}.xlsx")
    # Historical references contain the same checksums; paths are repaired on restore.
    package = destination / "fictional.zip"
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as zipped:
        for path in sorted(bundle.rglob("*")):
            if path.is_file():
                zipped.write(path, path.relative_to(destination).as_posix())
    return package
