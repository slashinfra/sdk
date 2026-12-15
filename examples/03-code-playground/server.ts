import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { Slashinfra } from "slashinfra";

const si = new Slashinfra();
const vm = await si.svms.getOrCreate({ name: "code-playground" });
const page = await readFile(new URL("./index.html", import.meta.url));

createServer(async (request, response) => {
  if (request.url === "/api") {
    const write = await vm.grants.create({
      methods: ["PUT"],
      paths: ["/home/user/main.py"],
      ttl: 900,
    });
    const run = await vm.grants.create({
      methods: ["POST"],
      paths: ["/usr/bin/python3"],
      args: ["/home/user/main.py"],
      ttl: 900,
    });
    response.writeHead(200, { "content-type": "application/json" });
    response.end(JSON.stringify({ write: write.url, run: run.url }));
    return;
  }
  response.writeHead(200, { "content-type": "text/html; charset=utf-8" }).end(page);
}).listen(Number(process.env.PORT ?? 3000), () => console.log("http://localhost:3000"));
