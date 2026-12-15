import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright
from slashinfra import Slashinfra

vm = Slashinfra().svms.get_or_create(name="live-desktop")
started = False


def drive() -> None:
    with sync_playwright() as playwright:
        tab = vm.browser.connect(playwright, headed=True).contexts[0].pages[0]  # the page on the desktop
        tab.goto("https://duckduckgo.com")
        tab.fill("input[name=q], textarea[name=q]", "SlashInfra")
        tab.keyboard.press("Enter")
        tab.wait_for_timeout(2000)
        tab.mouse.wheel(0, 1200)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        global started
        if self.path == "/api":
            if not started:
                started = True
                threading.Thread(target=drive, daemon=True).start()
            body, kind = json.dumps({"url": vm.desktop.link(ttl=900).url}).encode(), "application/json"
        else:
            body, kind = Path(__file__).with_name("index.html").read_bytes(), "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("content-type", kind)
        self.end_headers()
        self.wfile.write(body)


print("http://localhost:3000")
HTTPServer(("0.0.0.0", 3000), Handler).serve_forever()
