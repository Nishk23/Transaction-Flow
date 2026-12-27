#!/usr/bin/env bash
set -euo pipefail
mkdir -p build
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
uv export --locked --no-dev --no-emit-project -o "$tmp/runtime.txt" >/dev/null
uv pip install --python-version 3.13 --python-platform x86_64-manylinux_2_28 --target "$tmp/pkg" --only-binary :all: --require-hashes -r "$tmp/runtime.txt"
cp -R src/flow "$tmp/pkg/"
python3 - "$tmp/pkg" <<'PY'
from pathlib import Path
import sys, zipfile
base=Path(sys.argv[1])
with zipfile.ZipFile("build/lambda.zip","w") as archive:
    for f in sorted(base.rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts:
            info=zipfile.ZipInfo(f.relative_to(base).as_posix())
            info.external_attr=0o100644 << 16
            archive.writestr(info,f.read_bytes(),zipfile.ZIP_DEFLATED)
with zipfile.ZipFile("build/lambda.zip") as archive:
    assert not archive.testzip()
    assert sum(i.file_size for i in archive.infolist()) < 250*1024**2
    assert any("cpython-313-x86_64-linux-gnu.so" in n for n in archive.namelist())
    archive.extractall(base.parent/"test")
PY
if [[ $(uname -sm) == 'Linux x86_64' ]]; then
 (cd "$tmp/test" && python3 -S -c 'from flow.api import handler; from flow.worker import handler,failure')
fi
