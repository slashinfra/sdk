// SWE-bench-style evals: one prepared base snapshotted once, one fresh fork per case, a score table at the end.
import { readFile } from "node:fs/promises";
import { Slashinfra } from "slashinfra";
const demo = "/home/user/demo";
const cases: [string, string][] = [
  ["add", "app.add is off by one; add(2, 3) must be 5."],
  ["slugify", "app.slugify keeps punctuation: 'Hello, World!' must be 'hello-world'."],
  ["word_count", "app.word_count is not implemented; count each word."],
];
const setup =
  "cd /home/user/demo && uv venv -q --clear .venv && uv pip install -q --python .venv/bin/python pytest" +
  " && git init -q && git add -A" +
  " && git -c user.name=examples -c user.email=examples@slashinfra.com commit -q --allow-empty -m base";
const model = process.env.EVAL_MODEL ?? "claude-opus-5-5";
const si = new Slashinfra();
const base = await si.svms.getOrCreate({ name: `evals-${model}`, env: { ANTHROPIC_MODEL: model } });
await base.exec(["mkdir", "-p", `${demo}/tests`]);
const repo = new URL("./repo/", import.meta.url);
for (const path of ["app.py", "tests/__init__.py", "tests/test_app.py"])
  await base.files.write(`${demo}/${path}`, await readFile(new URL(path, repo)));
await base.exec(["/bin/bash", "-c", setup]);
const snapshot = await base.snapshots.create();
while ((await si.snapshots.get(snapshot.id)).state !== "ready") await new Promise((r) => setTimeout(r, 2000));
console.log(`model ${model}`);
let passed = 0;
for (const [name, task] of cases) {
  const started = Date.now();
  await using vm = await si.svms.create({ snapshot: snapshot.id, name: `eval-${name.replaceAll("_", "-")}` });
  await (await vm.agents.run({ agent: "claude", cwd: demo, prompt: `${task} Run .venv/bin/pytest -q.` })).wait();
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
