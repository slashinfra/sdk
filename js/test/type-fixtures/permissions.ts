import type { components } from "../../src/generated/api.js";
import type { Permission } from "../../src/index.js";

type Same<A, B> = [A] extends [B] ? ([B] extends [A] ? true : false) : false;
type Assert<T extends true> = T;
type GeneratedPermission = components["schemas"]["AccessRule"]["permissions"][number];

export type PermissionMatchesGenerated = Assert<Same<Permission, GeneratedPermission>>;
