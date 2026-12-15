import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { Slashinfra } from "slashinfra";

const si = new Slashinfra();
const vm = await si.svms.getOrCreate({ name: "app-builder" });
const run = await vm.agents.run({
  agent: "claude",
  cwd: "/home/user",
  prompt: "Build a todo app in /home/user/todo on port 3000.",
});
const app: { url?: string } = {};
void (async () => {
  await run.wait();
  app.url = (await vm.ports.share(3000, { ttl: 3600 })).url;
  console.log(`app: ${app.url}`);
})();
const page = await readFile(new URL("./index.html", import.meta.url));

createServer(async (request, response) => {
  if (request.url === "/api") {
    const grant = await vm.grants.terminal({ ttl: 900 });
    response.writeHead(200, { "content-type": "application/json" });
    response.end(JSON.stringify({ url: grant.url, name: run.name, app: app.url ?? null }));
    return;
  }
  response.writeHead(200, { "content-type": "text/html; charset=utf-8" }).end(page);
}).listen(Number(process.env.PORT ?? 3000), () => console.log("http://localhost:3000"));
