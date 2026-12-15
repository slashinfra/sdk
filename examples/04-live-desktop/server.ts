import { readFile } from "node:fs/promises";
import { createServer } from "node:http";
import { Slashinfra } from "slashinfra";

const si = new Slashinfra();
const vm = await si.svms.getOrCreate({ name: "live-desktop" });
await vm.desktop.start();
const page = await readFile(new URL("./index.html", import.meta.url));
let started = false;

const drive = async (): Promise<void> => {
  // Drive the desktop's own page, so the user watches this tab and keeps it after the script ends.
  const browser = await vm.browser.connect({ headed: true });
  const tab = browser.contexts()[0]!.pages()[0]!;
  await tab.goto("https://duckduckgo.com");
  await tab.fill("input[name=q], textarea[name=q]", "SlashInfra");
  await tab.keyboard.press("Enter");
  await tab.waitForTimeout(2000);
  await tab.mouse.wheel(0, 1200);
};

createServer(async (request, response) => {
  if (request.url === "/api") {
    if (!started) {
      started = true;
      drive().catch(console.error);
    }
    const view = await vm.desktop.link({ ttl: 900 });
    response.writeHead(200, { "content-type": "application/json" });
    response.end(JSON.stringify({ url: view.url }));
    return;
  }
  response.writeHead(200, { "content-type": "text/html; charset=utf-8" }).end(page);
}).listen(Number(process.env.PORT ?? 3000), () => console.log("http://localhost:3000"));
