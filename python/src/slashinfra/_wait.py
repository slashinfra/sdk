"""The wait of the sync and async implementations."""

from __future__ import annotations

import asyncio
import inspect
import time


async def AsyncSleep(seconds: float) -> None:  # noqa: N802 - token replaced by unasync
    await asyncio.sleep(seconds)


def sleep(seconds: float) -> None:
    time.sleep(seconds)


async def AsyncAwaitIfNeeded(value: object) -> None:  # noqa: N802 - token replaced by unasync
    if inspect.isawaitable(value):
        await value


def await_if_needed(value: object) -> None:
    del value
