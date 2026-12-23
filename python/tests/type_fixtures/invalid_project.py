from __future__ import annotations

from slashinfra import AsyncProjectClient, ProjectClient


def view_has_no_project_option(view: ProjectClient) -> None:
    view.svms.get("user-ada", project="other")
    view.svms.create(project="other")
    view.profiles.create(name="dev", project="other")
    view.connections.get("github", project="other")
    view.profiles.create(name="dev", github="conn_6f1c0f0e8a")
    view.secrets.create(name="openai", value="sk-test", project="other")
    view.usage.get(project="other")
    view.agent_sessions.list(project="other")


async def async_view_has_no_project_option(view: AsyncProjectClient) -> None:
    await view.svms.get("user-ada", project="other")
    await view.usage.get(project="other")
