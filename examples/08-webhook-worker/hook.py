import hashlib
import hmac
import json
import subprocess
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


class Hook(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["content-length"]))
        parts = dict(part.split("=", 1) for part in self.headers["x-slashinfra-signature"].split(","))
        with open("/home/user/webhook.secret") as file:
            secret = file.read().strip()
        expected = hmac.new(secret.encode(), parts["t"].encode() + b"." + body, hashlib.sha256).hexdigest()
        if abs(time.time() - int(parts["t"])) > 300 or not hmac.compare_digest(expected, parts["v1"]):
            self.send_response(401)
            self.end_headers()
            return
        message = json.loads(body)["message"]
        with open("/home/user/handled.log", "a") as log:
            log.write(f"{message['subject']}: {message['text']}\n")
        subprocess.run(["/usr/bin/inbox", "ack", message["id"]], check=False)
        self.send_response(204)
        self.end_headers()


HTTPServer(("0.0.0.0", 8080), Hook).serve_forever()
