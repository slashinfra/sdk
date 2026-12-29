from __future__ import annotations

from slashinfra import Slashinfra, Svm


def invalid_literals(si: Slashinfra, vm: Svm) -> None:
    vm.ports.open(3000, access="bogus")
    si.svms.create(toolsets=["bogus-toolset"])
    si.projects.access_rules.set("staging", rules=[{"from": {}, "to": {}, "permissions": ["bogus:permission"]}])
    si.projects.access_rules.put("staging", "workers", {"from": {}, "to": {}, "permissions": ["bogus:permission"]})
