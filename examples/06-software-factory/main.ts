// One prepared snapshot, one fork per issue, one coding agent per fork: every patch in parallel.
import { writeFileSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { Slashinfra } from "slashinfra";
const demo = "/home/user/demo";
const issues: [string, string][] = [
  ["add", "app.add is off by one; add(2, 3) must be 5."],
  ["slugify", "app.slugify keeps punctuation: 'Hello, World!' must be 'hello-world'."],
  ["word_count", "app.word_count is not implemented; count each word."],
];
const forkName = (issue: string): string => `factory-${issue.replace("_", "-")}`;
const setup =
  "cd /home/user/demo && uv venv -q --clear .venv && uv pip install -q --python .venv/bin/python pytest" +
  " && git init -q && git add -A && git -c user.name=si -c user.email=si@example.com commit -q --allow-empty -m base";
const si = new Slashinfra();
const base = await si.svms.getOrCreate({ name: "software-factory" });
await base.exec(["/bin/bash", "-c", `mkdir -p ${demo}/tests && printf '.venv\\n*.pyc\\n' > ${demo}/.gitignore`]);
const repo = new URL("./repo/", import.meta.url);
for (const path of ["app.py", "tests/__init__.py", "tests/test_app.py"]) {
  await base.files.write(`${demo}/${path}`, await readFile(new URL(path, repo)));
}
const baseSha = (await base.exec(["/bin/bash", "-c", `${setup} && git rev-parse HEAD`], { cwd: demo })).stdout.trim();
const snapshot = await base.snapshots.create();
while ((await si.snapshots.get(snapshot.id)).state !== "ready") await new Promise((r) => setTimeout(r, 2000));
const results = await Promise.all(
  issues.map(async ([issue, task]) => {
    const started = Date.now();
    await using fork = await si.svms.create({ snapshot: snapshot.id, name: forkName(issue) });
    await (await fork.agents.run({ agent: "claude", cwd: demo, prompt: `${task} Run .venv/bin/pytest -q.` })).wait();
    const check = await fork.exec([`${demo}/.venv/bin/pytest`, "-q", `tests/test_app.py::test_${issue}`], {
      cwd: demo,
      timeout: 30,
    });
    const diff = await fork.exec(["/bin/bash", "-c", `git add -A && git diff ${baseSha}`], { cwd: demo, timeout: 10 });
    writeFileSync(new URL(`./patches/${issue}.diff`, import.meta.url), diff.stdout);
    return `${issue}: ${check.exitCode === 0 ? "pass" : "fail"} in ${Math.round((Date.now() - started) / 1000)}s`;
  }),
);
for (const line of results) console.log(line);
await si.snapshots.delete(snapshot.id);
