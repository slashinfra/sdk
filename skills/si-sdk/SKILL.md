---
name: si-sdk
description: "Use when writing code that drives slashinfra from JavaScript/TypeScript or Python: create SVMs, exec, files, ports, agents through the official SDK."
---

# slashinfra SDK

Install the client:

```sh
npm install slashinfra
pip install slashinfra
```

Construct one client; `SI_API_KEY` comes from the environment, and `baseUrl`/`base_url` and `project` are optional.

```ts
import { Slashinfra } from "slashinfra";

const si = new Slashinfra();
```

```python
from slashinfra import Slashinfra

si = Slashinfra()
```

## Common tasks

### 1. Create an SVM and run a command in it

```ts
const vm = await si.svms.getOrCreate({ name: "web" });
const { stdout } = await vm.exec(["uname", "-a"]);
console.log(stdout);
```

```python
vm = si.svms.get_or_create(name="web")
result = vm.exec(["uname", "-a"])
print(result.stdout)
```

### 2. Put files on an SVM and get them back

```ts
const vm = await si.svms.getOrCreate({ name: "web" });
await vm.files.write("/home/user/app.py", "print('hi')\n");
console.log(await vm.files.read("/home/user/app.py"));
```

```python
vm = si.svms.get_or_create(name="web")
vm.files.write("/home/user/app.py", "print('hi')\n")
print(vm.files.read("/home/user/app.py"))
```

### 3. Serve a port and share its address

```ts
const vm = await si.svms.getOrCreate({ name: "web" });
const preview = await vm.ports.share(3000, { access: "public" });
console.log(preview.url);
```

```python
vm = si.svms.get_or_create(name="web")
preview = vm.ports.share(3000, access="public")
print(preview.url)
```

### 4. Run a coding agent on an SVM, follow it and resume it

```ts
const vm = await si.svms.getOrCreate({ name: "web" });
const run = await vm.agents.run({ agent: "claude", cwd: "/home/user/app", prompt: "Run the tests." });
for await (const event of run.events()) {
  if (event.type === "text") console.log(event.text);
}
const { exitCode, session } = await run.wait();
const next = await vm.agents.send(session, "Fix the failure.");
await next.wait();
console.log(exitCode, next.session);
```

```python
vm = si.svms.get_or_create(name="web")
run = vm.agents.run(agent="claude", cwd="/home/user/app", prompt="Run the tests.")
for event in run.events():
    if event.type == "text":
        print(event.text)
result = run.wait()
next_run = vm.agents.send(result.session, "Fix the failure.")
next_run.wait()
print(result.exit_code, next_run.session)
```

### 5. Snapshot an SVM and start another from it

```ts
const vm = await si.svms.getOrCreate({ name: "web" });
const snapshot = await vm.snapshots.create({ name: "base" });
const fork = await si.svms.create({ name: "web-fork", snapshot: snapshot.id });
console.log(snapshot.id, fork.name);
```

```python
vm = si.svms.get_or_create(name="web")
snapshot = vm.snapshots.create(name="base")
fork = si.svms.create(name="web-fork", snapshot=snapshot.id)
print(snapshot.id, fork.name)
```
