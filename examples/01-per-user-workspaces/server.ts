import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { Slashinfra } from "slashinfra";

const si = new Slashinfra();
const page = await readFile(new URL("./index.html", import.meta.url));

createServer(async (request, response) => {
  const path = new URL(request.url ?? "/", "http://localhost").pathname;
  if (path.startsWith("/u/") && request.headers.accept?.includes("application/json")) {
    const vm = await si.svms.getOrCreate({ name: `workspace-${path.split("/")[2]}` });
    const grant = await vm.grants.terminal({ ttl: 900 });
    console.log(`${vm.name}: ${vm.id} terminal grant until ${grant.expires_at}`);
    response.writeHead(200, { "content-type": "application/json" }).end(JSON.stringify({ url: grant.url }));
    return;
  }
  response.writeHead(200, { "content-type": "text/html; charset=utf-8" }).end(page);
}).listen(Number(process.env.PORT ?? 3000), () => console.log("http://localhost:3000"));
