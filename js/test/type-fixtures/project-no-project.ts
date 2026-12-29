import type { ProjectClient } from "../../src/index.js";

export async function projectHasNoProjectOption(view: ProjectClient): Promise<void> {
  // @ts-expect-error the view fixes the project
  await view.svms.get("build-1", { project: "other" });
  // @ts-expect-error the view fixes the project
  await view.svms.create({ name: "build-1", project: "other" });
  // @ts-expect-error the view fixes the project
  await view.profiles.create({ name: "dev", project: "other" });
  // @ts-expect-error github is removed
  await view.profiles.create({ name: "dev", github: "conn_6f1c0f0e8a" });
  // @ts-expect-error the view fixes the project
  await view.connections.get("github", { project: "other" });
  // @ts-expect-error the view fixes the project
  await view.secrets.create({ name: "openai", value: "sk-test", project: "other" });
  // @ts-expect-error the view fixes the project
  await view.usage.get({ project: "other" });
  // @ts-expect-error the view fixes the project
  await view.agentSessions.list({ project: "other" });
  await view.accessRules.set([{ from: {}, to: {}, permissions: ["svms:read"] }]);
  const { rules } = await view.accessRules.get();
  await view.accessRules.set(rules);
  await view.accessRules.put("workers", { from: {}, permissions: ["connections:read"] });
}
