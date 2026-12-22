// Generated from spec/sdk.json. Do not edit by hand.

export interface ClientErrorInfo {
  readonly fix?: string | undefined;
  readonly prevent?: string | undefined;
  readonly docs: string;
}

export const API_VERSION: string = "2026-12-10";
export const DEFAULT_BASE_URL: string = "https://api.slashinfra.com";
export const SVM_IDENTITY_PATH: string = "/usr/lib/slashinfra/bin/si-identity";

export const STATUS_CODES: Record<number, string> = {
  "400": "bad_request",
  "401": "unauthorized",
  "403": "forbidden",
  "404": "not_found",
  "405": "method_not_allowed",
  "408": "timeout",
  "409": "conflict",
  "412": "precondition_failed",
  "413": "payload_too_large",
  "416": "range_not_satisfiable",
  "421": "wrong_host",
  "429": "too_many_requests",
  "500": "internal",
  "503": "unavailable",
  "507": "insufficient_storage",
};

export const CLIENT_ERRORS: Record<string, ClientErrorInfo> = {
  api_key_missing: {
    fix: "Set SI_API_KEY to a key from https://console.slashinfra.com/keys, or pass the client option.",
    prevent: "Keep the key in a secret store or SI_API_KEY, never in code.",
    docs: "https://slashinfra.com/docs/platform/api-keys",
  },
  old_api_key: {
    fix: "Create a new key at https://console.slashinfra.com/keys and set SI_API_KEY to it.",
    prevent: "Create keys in the console; a key is shown once.",
    docs: "https://slashinfra.com/docs/platform/api-keys",
  },
  network_error: {
    fix: "Check the network and any proxy, then retry.",
    prevent: "Raise the client's retry limit for unstable networks.",
    docs: "https://slashinfra.com/docs/reference/sdks#retries-and-timeouts",
  },
  invalid_response: {
    fix: "Retry; if it repeats, update the SDK.",
    prevent: "Keep the SDK up to date.",
    docs: "https://slashinfra.com/docs/reference/sdks",
  },
  stream_ended: {
    fix: "Stream the session again: it resumes from the last event.",
    docs: "https://slashinfra.com/docs/platform/agent-sessions",
  },
  agent_failed: {
    fix: "Read the agent's terminal output for the cause.",
    docs: "https://slashinfra.com/docs/platform/agent-sessions",
  },
  agent_session: {
    fix: "Read the agent's terminal output for the cause.",
    docs: "https://slashinfra.com/docs/platform/agent-sessions",
  },
  aborted: {
    docs: "https://slashinfra.com/docs/reference/sdks",
  },
  invalid_signature: {
    fix: "Verify with the secret returned when the webhook was set or last rotated, and the raw request body.",
    prevent:
      "Store the webhook secret when you set the webhook; rotate it with vm.inbox.webhook.rotate() if it leaks.",
    docs: "https://slashinfra.com/docs/platform/email",
  },
  unexpected_redirect: {
    fix: "Check SI_BASE_URL: an access gate or another server answered instead of the SlashInfra API.",
    docs: "https://slashinfra.com/docs/reference/sdks",
  },
};

export const FIX_OVERRIDES: Record<string, string> = {
  unauthorized: "Set SI_API_KEY to a valid key from https://console.slashinfra.com/keys.",
};
