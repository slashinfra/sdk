"""The lock types of the sync and async implementations."""

from __future__ import annotations

import asyncio
import threading

AsyncLock = asyncio.Lock
Lock = threading.Lock
