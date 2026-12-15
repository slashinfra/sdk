import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from slashinfra import Slashinfra

vm = Slashinfra().svms.get_or_create(name="app-builder")
run = vm.agents.run(agent="claude", cwd="/home/user", prompt="Build a todo app in /home/user/todo on port 3000.")
app: dict[str, str] = {}


def publish() -> None:
    run.wait()
    app["url"] = vm.ports.share(3000, ttl=3600).url
    print(f"app: {app['url']}")


threading.Thread(target=publish, daemon=True).start()
page = Path(__file__).with_name("index.html").read_bytes()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/api":
            grant = vm.grants.terminal(ttl=900)
            info = {"url": grant.url, "name": run.name, "app": app.get("url")}
            self.reply(json.dumps(info).encode(), "application/json")
        else:
            self.reply(page, "text/html; charset=utf-8")

    def reply(self, body: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("content-type", kind)
        self.end_headers()
        self.wfile.write(body)


print("http://localhost:3000")
HTTPServer(("0.0.0.0", 3000), Handler).serve_forever()
