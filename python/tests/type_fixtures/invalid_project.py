from __future__ import annotations

from slashinfra import AsyncProjectClient, ProjectClient


def view_has_no_project_option(view: ProjectClient) -> None:
    view.svms.get("user-ada", project="other")
    view.svms.create(project="other")
    view.profiles.create(name="dev", project="other")
    view.secrets.create(name="openai", value="sk-test", project="other")
    view.databases.create(name="app", project="other")
    view.databases.list(project="other")
    view.usage.get(project="other")
    view.agent_sessions.list(project="other")


async def async_view_has_no_project_option(view: AsyncProjectClient) -> None:
    await view.svms.get("user-ada", project="other")
    await view.databases.list(project="other")
    await view.usage.get(project="other")
