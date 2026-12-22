# SWE-bench-style evals: one prepared base snapshotted once, one fresh fork per case, a score table at the end.
import json
import os
import time
from pathlib import Path

from slashinfra import Slashinfra

CONFIG = json.loads((Path(__file__).resolve().parent.parent / "shared" / "cases.json").read_text())
DEMO = CONFIG["demo"]
CASES = CONFIG["cases"]
REPO = Path(__file__).resolve().parent.parent / "shared" / "repo"
model = os.environ.get("EVAL_MODEL", "claude-opus-5-5")
base = (si := Slashinfra()).svms.get_or_create(name=f"evals-{model}", env={"ANTHROPIC_MODEL": model})
base.exec(["mkdir", "-p", f"{DEMO}/tests"])
for file in REPO.rglob("*.py"):
    base.files.write(f"{DEMO}/{file.relative_to(REPO)}", file.read_text())
base.exec(["/bin/bash", "-c", CONFIG["setup"]])
snapshot = base.snapshots.create()
while si.snapshots.get(snapshot.id).state != "ready":
    time.sleep(2)
print(f"model {model}")
passed = 0
for name, task in CASES:
    started = time.monotonic()
    with si.svms.create(snapshot=snapshot.id, name=f"eval-{name.replace('_', '-')}") as vm:
        vm.agents.run(agent="claude", cwd=DEMO, prompt=f"{task} {CONFIG['prompt_suffix']}").wait()
        grade = vm.exec([f"{DEMO}/.venv/bin/pytest", "-q", f"tests/test_app.py::test_{name}"], cwd=DEMO, timeout=30)
    ok = grade.exit_code == 0
    passed += ok
    print(f"{name:10} {'pass' if ok else 'fail'}  {time.monotonic() - started:5.0f}s")
print(f"pass rate {passed}/{len(CASES)}")
si.snapshots.delete(snapshot.id)
