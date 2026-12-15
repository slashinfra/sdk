# A worker VM that sleeps until a message arrives, handles it with a script, and idles again.
import time
from pathlib import Path

from slashinfra import Slashinfra

si = Slashinfra()
vm = si.svms.get_or_create(name="webhook-worker")
vm.files.write("/home/user/hook.py", Path(__file__).with_name("hook.py").read_text())
vm.files.write("/home/user/handled.log", "")
vm.services.add("hook", ["/usr/bin/python3", "/home/user/hook.py"], port=8080)
hook = vm.ports.share(8080, ttl=86400)
inbox = vm.inbox.set(enabled=True, webhook_url=hook.url)
secret = vm.inbox.webhook.rotate().webhook_secret
vm.files.write("/home/user/webhook.secret", secret or "")
vm.wait("paused", timeout=120)
vm.messages.send(subject="ci", text="Build 42 is green.")
vm.wait("running", timeout=60)
for _ in range(30):
    log = vm.files.read("/home/user/handled.log")
    if log:
        print(f"handled: {log.strip()}")
        break
    time.sleep(1)
print(f"inbox {inbox.address}: the VM sleeps again when nothing runs")
