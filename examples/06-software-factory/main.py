# One prepared snapshot, one fork per issue, one coding agent per fork: every patch in parallel.
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from slashinfra import Slashinfra

DEMO = "/home/user/demo"
ISSUES = [
    ("add", "app.add is off by one; add(2, 3) must be 5."),
    ("slugify", "app.slugify keeps punctuation; slugify('Hello, World!') must be 'hello-world'."),
    ("word_count", "app.word_count is not implemented; return how often each word appears."),
]
SETUP = (
    "cd /home/user/demo && uv venv -q --clear .venv && uv pip install -q --python .venv/bin/python pytest"
    " && git init -q && git add -A && git -c user.name=si -c user.email=si@example.com commit -q --allow-empty -m base"
)
base = (si := Slashinfra()).svms.get_or_create(name="software-factory")
base.exec(["/bin/bash", "-c", f"mkdir -p {DEMO}/tests && printf '.venv\\n*.pyc\\n' > {DEMO}/.gitignore"])
for file in (Path(__file__).parent / "repo").rglob("*.py"):
    base.files.write(f"{DEMO}/{file.relative_to(Path(__file__).parent / 'repo')}", file.read_text())
base_sha = base.exec(["/bin/bash", "-c", f"{SETUP} && git rev-parse HEAD"]).stdout.strip()
snapshot = base.snapshots.create()
while si.snapshots.get(snapshot.id).state != "ready":
    time.sleep(2)


def build(issue: str, task: str) -> str:
    started = time.monotonic()
    with Slashinfra().svms.create(snapshot=snapshot.id, name=f"factory-{issue.replace('_', '-')}") as fork:
        fork.agents.run(agent="claude", cwd=DEMO, prompt=f"{task} Run .venv/bin/pytest -q.").wait()
        check = fork.exec([f"{DEMO}/.venv/bin/pytest", "-q", f"tests/test_app.py::test_{issue}"], cwd=DEMO, timeout=30)
        diff = fork.exec(["/bin/bash", "-c", f"git add -A && git diff {base_sha}"], cwd=DEMO, timeout=10)
        (Path(__file__).parent / "patches" / f"{issue}.diff").write_text(diff.stdout)
    return f"{issue}: {'pass' if check.exit_code == 0 else 'fail'} in {time.monotonic() - started:.0f}s"


with ThreadPoolExecutor() as pool:
    print(*(future.result() for future in [pool.submit(build, issue, task) for issue, task in ISSUES]), sep="\n")
si.snapshots.delete(snapshot.id)
