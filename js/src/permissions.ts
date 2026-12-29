/** The named permissions of an API key and of an SVM access rule, in canonical order. */
export const PERMISSIONS = [
  "svms:read",
  "svms:create",
  "svms:write",
  "svms:exec",
  "svms:delete",
  "svms:snapshot",
  "messages:send",
  "messages:read",
  "messages:write",
  "snapshots:read",
  "snapshots:write",
  "secrets:read",
  "secrets:write",
  "profiles:read",
  "profiles:write",
  "schedules:read",
  "schedules:write",
  "databases:read",
  "databases:write",
  "projects:read",
  "projects:write",
  "access_rules:write",
  "keys:write",
  "ssh_keys:write",
  "connections:read",
  "connections:write",
  "connections:use",
  "usage:read",
  "audit:read",
  "infrastructure:write",
] as const;

/**
 * One named permission.
 *
 * @example
 * const permission: Permission = "svms:read";
 */
export type Permission = (typeof PERMISSIONS)[number];
