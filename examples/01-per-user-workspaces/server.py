import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse

from slashinfra import Slashinfra

si = Slashinfra()
page = Path(__file__).with_name("index.html").read_bytes()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path.startswith("/u/") and "application/json" in self.headers.get("accept", ""):
            vm = si.svms.get_or_create(name=f"workspace-{path.split('/')[2]}")
            grant = vm.grants.terminal(ttl=900)
            print(f"{vm.name}: {vm.id} terminal grant until {grant.expires_at}")
            body = json.dumps({"url": grant.url}).encode()
            self.send_response(200)
            self.send_header("content-type", "application/json")
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(200)
        self.send_header("content-type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(page)


HTTPServer(("0.0.0.0", 3000), Handler).serve_forever()
