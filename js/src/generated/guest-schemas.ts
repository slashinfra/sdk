// Generated from spec/guest-programs.json. Do not edit by hand.

export interface FieldSpec {
  type?: "string" | "integer" | "number" | "boolean" | "string_list" | "string_map";
  enum?: readonly string[];
  nullable?: boolean;
  min_length?: number;
}

export interface ProgramSpec {
  label: string;
  failure?: { status: number; code: string };
  not_found_exit?: number;
  log_dir?: string;
}

export const PROGRAM_SPECS: Record<string, ProgramSpec> = {
  svc: {
    path: "/usr/bin/svc",
    failure: {
      status: 200,
      code: "svc_failed",
    },
    label: "svc",
  },
  terminal: {
    path: "/usr/local/bin/terminal",
    failure: {
      status: 200,
      code: "terminal_failed",
    },
    not_found_exit: 3,
    label: "terminal",
  },
  desktop: {
    path: "/usr/bin/desktop",
    failure: {
      status: 200,
      code: "desktop_failed",
    },
    label: "program",
  },
  browser: {
    path: "/usr/bin/browser",
    failure: {
      status: 200,
      code: "browser_failed",
    },
    label: "program",
  },
  agent: {
    path: "/usr/local/bin/agent",
    failure: {
      status: 0,
      code: "agent_failed",
    },
    not_found_exit: 3,
    label: "agent",
  },
  job: {
    path: "/usr/bin/job",
    log_dir: "/var/log/jobs",
  },
};

export const RESPONSE_SCHEMAS: Record<string, Record<string, FieldSpec>> = {
  Service: {
    name: {
      type: "string",
    },
    state: {
      enum: ["stopped", "starting", "running", "backoff"],
    },
    pid: {
      type: "integer",
      nullable: true,
    },
    restarts: {
      type: "integer",
    },
    port: {
      type: "integer",
      nullable: true,
    },
    command: {
      type: "string_list",
    },
    dir: {
      type: "string",
      nullable: true,
    },
    env: {
      type: "string_map",
    },
    needs: {
      type: "string_list",
    },
  },
  Terminal: {
    name: {
      type: "string",
    },
    command: {
      type: "string_list",
    },
    state: {
      enum: ["running", "exited"],
    },
    exit_code: {
      type: "integer",
      nullable: true,
    },
    labels: {
      type: "string_map",
    },
    created_ms: {
      type: "integer",
    },
  },
  TerminalCreated: {
    name: {
      type: "string",
      min_length: 1,
    },
  },
  Cursor: {
    x: {
      type: "integer",
    },
    y: {
      type: "integer",
    },
  },
  AgentSession: {
    session: {
      type: "string",
    },
    agent: {
      enum: ["claude", "codex", "opencode"],
    },
    state: {
      enum: ["working", "blocked", "done", "error"],
    },
    name: {
      type: "string",
    },
    cwd: {
      type: "string",
    },
    updated_ms: {
      type: "integer",
    },
  },
};
