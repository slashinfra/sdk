# SWE-bench-style evals: one prepared base snapshotted once, one fresh fork per case, a score table at the end.
import os
import time
from pathlib import Path

from slashinfra import Slashinfra

DEMO = "/home/user/demo"
CASES = [
    ("add", "app.add is off by one; add(2, 3) must be 5."),
    ("slugify", "app.slugify keeps punctuation; slugify('Hello, World!') must be 'hello-world'."),
    ("word_count", "app.word_count is not implemented; return how often each word appears."),
]
SETUP = (
    "cd /home/user/demo && uv venv -q --clear .venv && uv pip install -q --python .venv/bin/python pytest"
    " && git init -q && git add -A"
    " && git -c user.name=examples -c user.email=examples@slashinfra.com commit -q --allow-empty -m base"
)
model = os.environ.get("EVAL_MODEL", "claude-opus-5-5")

base = (si := Slashinfra()).svms.get_or_create(name=f"evals-{model}", env={"ANTHROPIC_MODEL": model})
base.exec(["mkdir", "-p", f"{DEMO}/tests"])
for file in (Path(__file__).parent / "repo").rglob("*.py"):
    base.files.write(f"{DEMO}/{file.relative_to(Path(__file__).parent / 'repo')}", file.read_text())
base.exec(["/bin/bash", "-c", SETUP])
snapshot = base.snapshots.create()
while si.snapshots.get(snapshot.id).state != "ready":
    time.sleep(2)
print(f"model {model}")
passed = 0
for name, task in CASES:
    started = time.monotonic()
    with si.svms.create(snapshot=snapshot.id, name=f"eval-{name.replace('_', '-')}") as vm:
        vm.agents.run(agent="claude", cwd=DEMO, prompt=f"{task} Run .venv/bin/pytest -q.").wait()
        grade = vm.exec([f"{DEMO}/.venv/bin/pytest", "-q", f"tests/test_app.py::test_{name}"], cwd=DEMO, timeout=30)
    ok = grade.exit_code == 0
    passed += ok
    print(f"{name:10} {'pass' if ok else 'fail'}  {time.monotonic() - started:5.0f}s")
print(f"pass rate {passed}/{len(CASES)}")
si.snapshots.delete(snapshot.id)
