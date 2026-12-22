r"""SVM handles that a grant authorizes, without an API key.

A grant is the `url` of a `Grant`: `https://<id>.<domain>/?si_access=<jwt>`.
The handles here send that token in `X-Si-Authorization` and never in the URL,
and reach only the SVM API: exec, files and jobs. The link itself opens in a
browser, where the gate moves its token into the page's fragment and a cookie,
so no HTTP request carries it there either.

Example:
    >>> from slashinfra.grant import Svm
    >>> vm = Svm.from_grant(grant.url)
    >>> vm.exec("echo hi").stdout
    'hi\\n'
"""

from __future__ import annotations

from ._async._grant import AsyncSvm
from ._sync._grant import Svm

__all__ = ["AsyncSvm", "Svm"]
