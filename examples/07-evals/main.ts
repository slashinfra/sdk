// SWE-bench-style evals: one prepared base snapshotted once, one fresh fork per case, a score table at the end.
import { readFile } from "node:fs/promises";
import { Slashinfra } from "slashinfra";
import config from "../shared/cases.json" with { type: "json" };
const { demo, setup, prompt_suffix: promptSuffix } = config;
const cases: [string, string][] = config.cases.map(([name, task]) => [String(name), String(task)]);
const model = process.env.EVAL_MODEL ?? "claude-opus-5-5";
const si = new Slashinfra();
const base = await si.svms.getOrCreate({ name: `evals-${model}`, env: { ANTHROPIC_MODEL: model } });
await base.exec(["mkdir", "-p", `${demo}/tests`]);
const repo = new URL("../shared/repo/", import.meta.url);
for (const path of ["app.py", "tests/__init__.py", "tests/test_app.py"]) {
  await base.files.write(`${demo}/${path}`, await readFile(new URL(path, repo)));
}
await base.exec(["/bin/bash", "-c", setup]);
const snapshot = await base.snapshots.create();
while ((await si.snapshots.get(snapshot.id)).state !== "ready") await new Promise((r) => setTimeout(r, 2000));
console.log(`model ${model}`);
let passed = 0;
for (const [name, task] of cases) {
  const started = Date.now();
  await using vm = await si.svms.create({ snapshot: snapshot.id, name: `eval-${name.replaceAll("_", "-")}` });
  await (await vm.agents.run({ agent: "claude", cwd: demo, prompt: `${task} ${promptSuffix}` })).wait();
  const grade = await vm.exec([`${demo}/.venv/bin/pytest`, "-q", `tests/test_app.py::test_${name}`], {
    cwd: demo,
    timeout: 30,
  });
  if (grade.exitCode === 0) passed += 1;
  console.log(
    `${name.padEnd(10)} ${grade.exitCode === 0 ? "pass" : "fail"}  ${Math.round((Date.now() - started) / 1000)}s`,
  );
}
console.log(`pass rate ${passed}/${cases.length}`);
await si.snapshots.delete(snapshot.id);
