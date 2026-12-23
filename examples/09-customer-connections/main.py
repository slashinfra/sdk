# One project for each customer: their agents get the customer's API key by label, and no VM holds the key.
import os

from slashinfra import Slashinfra

si = Slashinfra()
customer = "customer-acme"
if customer not in [project.name for project in si.projects.list()]:
    si.projects.create(customer)
acme = si.project(customer)
for name in ["support", "research"]:
    acme.svms.get_or_create(name=name, labels={"role": "agent"})
billing = acme.connections.create(
    provider="api_key",
    name="billing",
    hosts=["api.example.com"],
    key=os.environ["CUSTOMER_API_KEY"],
    send_as={"header": "x-api-key"},
)
page = acme.connections.attach("billing", labels={"role": "agent"})
print("attached", [svm.name for svm in page.attached])
for failure in page.failed:
    print("not attached", failure.name, failure.code)
page = acme.connections.detach("billing", labels={"role": "agent"})
print("detached", [svm.name for svm in page.detached])
acme.connections.delete(billing.id)
