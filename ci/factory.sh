#!/usr/bin/env bash
# Run after npm ci --prefix studio. Requires Python 3.12 + PyYAML, Node 22+,
# and playwright-core on NODE_PATH. Set AGENTC_CHROMIUM to a system Chromium
# executable to use it instead of the browser installed by Playwright.
set -euo pipefail
cd "$(dirname "$0")/.."

export PYTHONDONTWRITEBYTECODE=1
export NODE_PATH="${NODE_PATH:-$HOME/.cache/agentc-tools/node_modules}"
python3 -c 'import yaml'
node -e 'require("playwright-core")'
test -x studio/node_modules/.bin/prettier || {
  echo 'Install the locked Studio dependencies with npm ci --prefix studio' >&2
  exit 1
}

echo 'Checking source files'
studio/node_modules/.bin/prettier --check \
  studio/factory.tsx studio/factory.test.cjs studio/fullstack.test.cjs studio/records.test.cjs studio/chat-home.tsx studio/chat-home.css \
  skills/agentc/scripts/factory_*.js
for file in studio/factory.test.cjs studio/fullstack.test.cjs studio/records.test.cjs skills/agentc/scripts/factory_*.js; do
  node --check "$file"
done

# Build outside the checkout so running the checks cannot rewrite a stale
# checked-in bundle before the comparison. npm run build includes tsc --noEmit.
python3 -W error::SyntaxWarning - <<'PY'
from pathlib import Path
import shutil
import subprocess
import tempfile

for pattern in ("skills/agentc/scripts/factory*.py", "tests/test_factory*.py"):
    for path in Path().glob(pattern):
        compile(path.read_bytes(), str(path), "exec")
with tempfile.TemporaryDirectory(prefix="factory-check-") as directory:
    project = Path(directory)
    source = project / "studio"
    defaults = Path("skills/agentc/scripts/model_defaults.json")
    (project / defaults).parent.mkdir(parents=True)
    shutil.copyfile(defaults, project / defaults)
    shutil.copytree("studio", source, ignore=shutil.ignore_patterns("node_modules"))
    (source / "node_modules").symlink_to(Path("studio/node_modules").resolve(), target_is_directory=True)
    subprocess.run(["npm", "run", "build"], cwd=source, check=True)
    bundle = Path("skills/agentc/studio")
    subprocess.run(["diff", "-qr", "--exclude=index.html", str(bundle), str(project / bundle)], check=True)
PY

echo 'Running factory regression tests'
python3 -m unittest discover -s tests -p 'test_factory*.py' -v
echo 'Exercising Studio and its downloaded app in Chromium'
timeout 90s node studio/factory.test.cjs
echo 'Exercising Studio database generation, download and the deployed local school service'
timeout 90s node studio/fullstack.test.cjs
timeout 90s node studio/records.test.cjs
