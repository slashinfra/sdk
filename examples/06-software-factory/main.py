# One prepared snapshot, one fork per issue, one coding agent per fork: every patch in parallel.
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from slashinfra import Slashinfra

CONFIG = json.loads((Path(__file__).resolve().parent.parent / "shared" / "cases.json").read_text())
DEMO = CONFIG["demo"]
CASES = CONFIG["cases"]
REPO = Path(__file__).resolve().parent.parent / "shared" / "repo"
base = (si := Slashinfra()).svms.get_or_create(name="software-factory")
base.exec(["/bin/bash", "-c", f"mkdir -p {DEMO}/tests && printf '.venv\\n*.pyc\\n' > {DEMO}/.gitignore"])
for file in REPO.rglob("*.py"):
    base.files.write(f"{DEMO}/{file.relative_to(REPO)}", file.read_text())
base_sha = base.exec(["/bin/bash", "-c", f"{CONFIG['setup']} && git rev-parse HEAD"]).stdout.strip()
snapshot = base.snapshots.create()
while si.snapshots.get(snapshot.id).state != "ready":
    time.sleep(2)


def build(issue: str, task: str) -> str:
    started = time.monotonic()
    with Slashinfra().svms.create(snapshot=snapshot.id, name=f"factory-{issue.replace('_', '-')}") as fork:
        fork.agents.run(agent="claude", cwd=DEMO, prompt=f"{task} {CONFIG['prompt_suffix']}").wait()
        check = fork.exec([f"{DEMO}/.venv/bin/pytest", "-q", f"tests/test_app.py::test_{issue}"], cwd=DEMO, timeout=30)
        diff = fork.exec(["/bin/bash", "-c", f"git add -A && git diff {base_sha}"], cwd=DEMO, timeout=10)
        (Path(__file__).parent / "patches" / f"{issue}.diff").write_text(diff.stdout)
    return f"{issue}: {'pass' if check.exit_code == 0 else 'fail'} in {time.monotonic() - started:.0f}s"


with ThreadPoolExecutor() as pool:
    print(*(future.result() for future in [pool.submit(build, issue, task) for issue, task in CASES]), sep="\n")
si.snapshots.delete(snapshot.id)
