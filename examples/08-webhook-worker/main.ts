// A worker VM that sleeps until a message arrives, handles it with a script, and idles again.
import { readFile } from "node:fs/promises";
import { Slashinfra } from "slashinfra";

const si = new Slashinfra();
const vm = await si.svms.getOrCreate({ name: "webhook-worker" });
await vm.files.write("/home/user/hook.py", await readFile(new URL("./hook.py", import.meta.url)));
await vm.files.write("/home/user/handled.log", "");
await vm.services.add("hook", ["/usr/bin/python3", "/home/user/hook.py"], { port: 8080 });
const hook = await vm.ports.share(8080, { ttl: 86400 });
const inbox = await vm.inbox.set({ enabled: true, webhook_url: hook.url });
const secret = (await vm.inbox.webhook.rotate()).webhook_secret;
await vm.files.write("/home/user/webhook.secret", secret ?? "");
await vm.wait("paused", { timeout: 120 });
await vm.messages.send({ subject: "ci", text: "Build 42 is green." });
await vm.wait("running", { timeout: 60 });
for (let attempt = 0; attempt < 30; attempt += 1) {
  const log = await vm.files.read("/home/user/handled.log");
  if (log !== "") {
    console.log(`handled: ${log.trim()}`);
    break;
  }
  await new Promise((resolve) => setTimeout(resolve, 1000));
}
console.log(`inbox ${inbox.address}: the VM sleeps again when nothing runs`);
