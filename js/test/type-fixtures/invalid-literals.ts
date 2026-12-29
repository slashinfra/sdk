import type { Slashinfra, Svm } from "../../src/index.js";

export async function invalidLiterals(si: Slashinfra, vm: Svm): Promise<void> {
  // @ts-expect-error access is "authenticated" | "public" from the spec
  await vm.ports.open(3000, { access: "bogus" });
  // @ts-expect-error toolsets items are catalog toolset names from the spec
  await si.svms.create({ toolsets: ["bogus-toolset"] });
  const view = si.project("staging");
  // @ts-expect-error permissions come from the permission list
  await view.accessRules.set([{ from: {}, to: {}, permissions: ["bogus:permission"] }]);
  // @ts-expect-error permissions come from the permission list
  await view.accessRules.put("workers", { from: {}, to: {}, permissions: ["bogus:permission"] });
}
