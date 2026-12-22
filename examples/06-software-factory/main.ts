// One prepared snapshot, one fork per issue, one coding agent per fork: every patch in parallel.
import { writeFileSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { Slashinfra } from "slashinfra";
import config from "../shared/cases.json" with { type: "json" };
const { demo, setup, prompt_suffix: promptSuffix } = config;
const cases: [string, string][] = config.cases.map(([name, task]) => [String(name), String(task)]);
const forkName = (issue: string): string => `factory-${issue.replace("_", "-")}`;
const si = new Slashinfra();
const base = await si.svms.getOrCreate({ name: "software-factory" });
await base.exec(["/bin/bash", "-c", `mkdir -p ${demo}/tests && printf '.venv\\n*.pyc\\n' > ${demo}/.gitignore`]);
const repo = new URL("../shared/repo/", import.meta.url);
for (const path of ["app.py", "tests/__init__.py", "tests/test_app.py"]) {
  await base.files.write(`${demo}/${path}`, await readFile(new URL(path, repo)));
}
const baseSha = (await base.exec(["/bin/bash", "-c", `${setup} && git rev-parse HEAD`], { cwd: demo })).stdout.trim();
const snapshot = await base.snapshots.create();
while ((await si.snapshots.get(snapshot.id)).state !== "ready") await new Promise((r) => setTimeout(r, 2000));
const results = await Promise.all(
  cases.map(async ([issue, task]) => {
    const started = Date.now();
    await using fork = await si.svms.create({ snapshot: snapshot.id, name: forkName(issue) });
    await (await fork.agents.run({ agent: "claude", cwd: demo, prompt: `${task} ${promptSuffix}` })).wait();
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
