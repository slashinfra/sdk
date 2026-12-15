import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from slashinfra import Slashinfra

si = Slashinfra()
vm = si.svms.get_or_create(name="code-playground")
page = Path(__file__).with_name("index.html").read_bytes()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/api":
            write = vm.grants.create(methods=["PUT"], paths=["/home/user/main.py"], ttl=900)
            run = vm.grants.create(methods=["POST"], paths=["/usr/bin/python3"], args=["/home/user/main.py"], ttl=900)
            self.reply(json.dumps({"write": write.url, "run": run.url}).encode(), "application/json")
        else:
            self.reply(page, "text/html; charset=utf-8")

    def reply(self, body: bytes, kind: str) -> None:
        self.send_response(200)
        self.send_header("content-type", kind)
        self.end_headers()
        self.wfile.write(body)


HTTPServer(("0.0.0.0", 3000), Handler).serve_forever()
