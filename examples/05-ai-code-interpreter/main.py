# Claude writes code; the tool runs it in a throwaway VM and returns the output.
from anthropic import Anthropic
from anthropic.types import MessageParam, TextBlock, ToolParam, ToolResultBlockParam
from slashinfra import Slashinfra

TOOL: ToolParam = {
    "name": "run_python",
    "description": "Run Python in /home/user and return its output; save the chart as /home/user/chart.svg.",
    "input_schema": {"type": "object", "properties": {"code": {"type": "string"}}, "required": ["code"]},
}
PROMPT = (
    "Fetch https://raw.githubusercontent.com/vega/vega-datasets/main/data/stocks.csv with urllib, "
    "plot the series as an SVG at /home/user/chart.svg (install matplotlib in the VM if you need it), "
    "then tell me which symbol grew more."
)
si = Slashinfra()
claude = Anthropic()
messages: list[MessageParam] = [{"role": "user", "content": PROMPT}]

with si.svms.create() as vm:
    while True:
        reply = claude.messages.create(model="claude-opus-5-5", max_tokens=4096, tools=[TOOL], messages=messages)
        if reply.stop_reason != "tool_use":
            print("".join(block.text for block in reply.content if isinstance(block, TextBlock)))
            break
        messages.append({"role": "assistant", "content": reply.content})
        results: list[ToolResultBlockParam] = []
        for block in reply.content:
            if block.type == "tool_use":
                vm.files.write("/home/user/code.py", str(block.input["code"]))
                run = vm.exec(["/usr/bin/python3", "/home/user/code.py"], timeout=30)
                results.append({"type": "tool_result", "tool_use_id": block.id, "content": run.stdout + run.stderr})
        messages.append({"role": "user", "content": results})
    print(vm.files.read("/home/user/chart.svg").splitlines()[0])
