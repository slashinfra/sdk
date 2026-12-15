// Claude writes code; the tool runs it in a throwaway VM and returns the output.
import Anthropic from "@anthropic-ai/sdk";
import { Slashinfra } from "slashinfra";

const tools: Anthropic.Tool[] = [
  {
    name: "run_python",
    description: "Run Python in /home/user; save the chart as /home/user/chart.svg.",
    input_schema: { type: "object", properties: { code: { type: "string" } }, required: ["code"] },
  },
];
const prompt =
  "Fetch https://raw.githubusercontent.com/vega/vega-datasets/main/data/stocks.csv with urllib, plot the series as an SVG at /home/user/chart.svg, then tell me which symbol grew more.";
const codeOf = (input: unknown): string =>
  typeof input === "object" && input !== null && "code" in input ? String(input.code) : "";

const si = new Slashinfra();
const claude = new Anthropic();
const messages: Anthropic.MessageParam[] = [{ role: "user", content: prompt }];

await using vm = await si.svms.create();
for (;;) {
  const reply = await claude.messages.create({ model: "claude-opus-5-5", max_tokens: 4096, tools, messages });
  if (reply.stop_reason !== "tool_use") {
    console.log(reply.content.flatMap((block) => (block.type === "text" ? [block.text] : [])).join(""));
    break;
  }
  messages.push({ role: "assistant", content: reply.content });
  const results: Anthropic.ToolResultBlockParam[] = [];
  for (const block of reply.content) {
    if (block.type === "tool_use") {
      await vm.files.write("/home/user/code.py", codeOf(block.input));
      const run = await vm.exec(["/usr/bin/python3", "/home/user/code.py"], { timeout: 30 });
      results.push({ type: "tool_result", tool_use_id: block.id, content: run.stdout + run.stderr });
    }
  }
  messages.push({ role: "user", content: results });
}
console.log((await vm.files.read("/home/user/chart.svg")).slice(0, 60));
