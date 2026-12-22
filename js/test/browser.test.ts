import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { Svm } from "../src/browser.js";
import { recordingFetch, sse, text, step } from "./helpers.js";

const GRANT = "https://6f1c0f0e8a.slashinfra.dev/?si_access=jwt.token";
const EXIT = 'event: exit\ndata: {"code":0,"timed_out":false}\n\n';

interface FakeEvent {
  data?: string | ArrayBuffer | ArrayBufferView;
  code?: number;
}

class FakeWebSocket {
  static readonly all: FakeWebSocket[] = [];

  readonly url: string;
  readonly protocols: string[];
  readonly sent: (string | Uint8Array)[] = [];
  readonly #listeners = new Map<string, ((event: FakeEvent) => void)[]>();
  binaryType: BinaryType = "blob";
  readyState = 0;

  constructor(url: string | URL, protocols: string[] = []) {
    this.url = String(url);
    this.protocols = protocols;
    FakeWebSocket.all.push(this);
  }

  addEventListener(type: string, listener: (event: FakeEvent) => void): void {
    const listeners = this.#listeners.get(type) ?? [];
    listeners.push(listener);
    this.#listeners.set(type, listeners);
  }

  send(data: string | ArrayBufferView): void {
    this.sent.push(
      typeof data === "string"
        ? data
        : new Uint8Array(data.buffer, data.byteOffset, data.byteLength),
    );
  }

  close(code = 1005): void {
    if (this.readyState === 3) {
      return;
    }
    this.readyState = 3;
    this.#dispatch("close", { code });
  }

  open(): void {
    this.readyState = 1;
    this.#dispatch("open", {});
  }

  message(data: string | ArrayBuffer | ArrayBufferView): void {
    this.#dispatch("message", { data });
  }

  serverClose(code: number): void {
    this.readyState = 3;
    this.#dispatch("close", { code });
  }

  strings(): string[] {
    return this.sent.filter((item): item is string => typeof item === "string");
  }

  bytes(): Uint8Array[] {
    return this.sent.filter((item): item is Uint8Array => typeof item !== "string");
  }

  #dispatch(type: string, event: FakeEvent): void {
    for (const listener of this.#listeners.get(type) ?? []) {
      listener(event);
    }
  }
}

function fakeWebSocket(): typeof WebSocket {
  return FakeWebSocket as unknown as typeof WebSocket;
}

function browserVm(
  handler: (request: Request, index: number) => Response | Promise<Response> = () => sse([EXIT]),
) {
  const recorder = recordingFetch(handler);
  const vm = Svm.fromGrant(GRANT, { fetch: recorder.fetch, WebSocket: fakeWebSocket() });
  return { vm, requests: recorder.requests };
}

/**
 * Advance a faked timer and settle the promise its callback starts. Vitest's `advanceTimersByTimeAsync` is absent from bun's
 * `vi`, so the microtask queue is drained by hand; the callback's async work is a refresh and a URL parse, no timer.
 */
async function advanceTimers(ms: number): Promise<void> {
  vi.advanceTimersByTime(ms);
  for (let tick = 0; tick < 10; tick += 1) {
    await Promise.resolve();
  }
}

beforeEach(() => {
  FakeWebSocket.all.length = 0;
});

afterEach(() => {
  vi.useRealTimers();
});

it("runs the browser scenarios", async () => {
  FakeWebSocket.all.length = 0;
  await step("parses the origin and token, and refuses a URL without one", async () => {
    const vm = Svm.fromGrant(GRANT, { fetch: recordingFetch(() => sse([])).fetch });
    expect(vm.url).toBe("https://6f1c0f0e8a.slashinfra.dev");
    expect(vm.host).toBe("6f1c0f0e8a.slashinfra.dev");
    const labeled = Svm.fromGrant("https://quiet-otter-k4m2.slashinfra.dev/?si_access=jwt.token", {
      fetch: recordingFetch(() => sse([])).fetch,
    });
    expect(labeled.host).toBe("quiet-otter-k4m2.slashinfra.dev");

    expect(() => Svm.fromGrant("https://6f1c0f0e8a.slashinfra.dev/")).toThrow(TypeError);
    expect(() => Svm.fromGrant("https://6f1c0f0e8a.slashinfra.dev/?si_access=si_live_key")).toThrow(
      TypeError,
    );
    expect(() => Svm.fromGrant("not a url")).toThrow(TypeError);
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("sends exec with X-Si-Authorization and no si_access in the URL", async () => {
    const { vm, requests } = browserVm(() => sse(['event: stdout\ndata: "hi\\n"\n\n', EXIT]));

    const result = await vm.exec("echo hi");

    const url = new URL(requests[0]?.url ?? "");
    expect(result).toEqual({ exitCode: 0, stdout: "hi\n", stderr: "", timedOut: false });
    expect(requests[0]?.method).toBe("POST");
    expect(url.origin).toBe("https://6f1c0f0e8a.slashinfra.dev");
    expect(url.pathname).toBe("/bin/bash");
    expect(url.searchParams.getAll("arg")).toEqual(["-c", "echo hi"]);
    expect(url.searchParams.has("si_access")).toBe(false);
    expect(requests[0]?.headers.get("x-si-authorization")).toBe("Bearer jwt.token");
    expect(requests[0]?.headers.get("authorization")).toBeNull();
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("reads files through the same grant transport", async () => {
    const { vm, requests } = browserVm(() => text("hello"));

    expect(await vm.files.read("/home/user/notes.txt")).toBe("hello");

    expect(requests[0]?.method).toBe("GET");
    expect(requests[0]?.url).toBe("https://6f1c0f0e8a.slashinfra.dev/home/user/notes.txt");
    expect(requests[0]?.headers.get("x-si-authorization")).toBe("Bearer jwt.token");
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step(
    "offers the grant as the si.grant subprotocol and sends the initial size on open",
    async () => {
      const { vm } = browserVm();

      const socket = vm.terminalSocket({ program: "/bin/bash", cols: 100, rows: 30 });

      const socketImpl = FakeWebSocket.all[0];
      const url = new URL(socketImpl?.url ?? "");
      expect(FakeWebSocket.all).toHaveLength(1);
      expect(socketImpl?.binaryType).toBe("arraybuffer");
      expect(url.protocol).toBe("wss:");
      expect(url.host).toBe("6f1c0f0e8a.slashinfra.dev");
      expect(url.pathname).toBe("/bin/bash");
      expect(url.searchParams.has("si_access")).toBe(false);
      expect(socketImpl?.protocols).toEqual(["si.grant.jwt.token"]);

      socketImpl?.open();
      expect(socketImpl?.strings()).toEqual(['{"cols":100,"rows":30}']);
      socket.close();
    },
  );
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("sends input as binary frames, queued until open, and resize as text", async () => {
    const { vm } = browserVm();
    const socket = vm.terminalSocket({ cols: 80, rows: 24 });
    const socketImpl = FakeWebSocket.all[0];

    socket.send("ls\r");
    socketImpl?.open();
    socket.send(new Uint8Array([1, 2]));
    socket.resize(120, 40);

    expect(socketImpl?.bytes().map((bytes) => Array.from(bytes))).toEqual([
      Array.from(new TextEncoder().encode("ls\r")),
      [1, 2],
    ]);
    expect(socketImpl?.strings()).toEqual(['{"cols":80,"rows":24}', '{"cols":120,"rows":40}']);
    socket.close();
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("sends presence every 10 s while the document is visible", async () => {
    vi.useFakeTimers();
    const previous = Object.getOwnPropertyDescriptor(globalThis, "document");
    Object.defineProperty(globalThis, "document", {
      value: { visibilityState: "visible" },
      configurable: true,
    });
    try {
      const { vm } = browserVm();
      const socket = vm.terminalSocket();
      const socketImpl = FakeWebSocket.all[0];
      socketImpl?.open();

      vi.advanceTimersByTime(9_999);
      expect(socketImpl?.strings()).toEqual(['{"cols":80,"rows":24}']);

      vi.advanceTimersByTime(1);
      expect(socketImpl?.strings()).toEqual(['{"cols":80,"rows":24}', '{"present":true}']);

      Object.defineProperty(globalThis, "document", {
        value: { visibilityState: "hidden" },
        configurable: true,
      });
      vi.advanceTimersByTime(10_000);
      expect(socketImpl?.strings()).toHaveLength(2);
      socket.close();
    } finally {
      if (previous === undefined) {
        Reflect.deleteProperty(globalThis, "document");
      } else {
        Object.defineProperty(globalThis, "document", previous);
      }
    }
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("reports close 1000 as ended and 4001 as slept without reconnecting", async () => {
    const ended = browserVm();
    const endedSocket = ended.vm.terminalSocket();
    const endedReasons: string[] = [];
    endedSocket.onClose((reason) => {
      endedReasons.push(reason);
    });
    FakeWebSocket.all[0]?.serverClose(1000);
    expect(endedReasons).toEqual(["ended"]);

    FakeWebSocket.all.length = 0;
    const slept = browserVm();
    const sleptSocket = slept.vm.terminalSocket();
    const sleptReasons: string[] = [];
    sleptSocket.onClose((reason) => {
      sleptReasons.push(reason);
    });
    FakeWebSocket.all[0]?.serverClose(4001);
    expect(sleptReasons).toEqual(["slept"]);
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step(
    "attaches to a named persistent terminal and reattaches after close 4001",
    async () => {
      vi.useFakeTimers();
      const { vm } = browserVm();
      const socket = vm.terminalSocket({ name: "dev" });
      const reasons: string[] = [];
      socket.onClose((reason) => {
        reasons.push(reason);
      });

      const first = FakeWebSocket.all[0];
      const url = new URL(first?.url ?? "");
      expect(url.pathname).toBe("/bin/terminal");
      expect(url.searchParams.get("name")).toBe("dev");
      expect(url.searchParams.has("si_access")).toBe(false);
      expect(first?.protocols).toEqual(["si.grant.jwt.token"]);

      first?.open();
      first?.serverClose(4001);
      expect(reasons).toEqual([]);
      expect(FakeWebSocket.all).toHaveLength(1);

      vi.advanceTimersByTime(1_000);
      expect(FakeWebSocket.all).toHaveLength(2);
      expect(new URL(FakeWebSocket.all[1]?.url ?? "").searchParams.get("name")).toBe("dev");
      socket.close();
      expect(reasons).toEqual(["closed"]);
    },
  );
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("closes with closed after a user close", async () => {
    const { vm } = browserVm();
    const socket = vm.terminalSocket();
    const reasons: string[] = [];
    socket.onClose((reason) => {
      reasons.push(reason);
    });

    socket.close();

    expect(reasons).toEqual(["closed"]);
    expect(FakeWebSocket.all[0]?.readyState).toBe(3);
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("reconnects after an abnormal close with 1, 2 and 4 second backoff", async () => {
    vi.useFakeTimers();
    const { vm } = browserVm();
    const socket = vm.terminalSocket();
    const reasons: string[] = [];
    socket.onClose((reason) => {
      reasons.push(reason);
    });

    FakeWebSocket.all[0]?.serverClose(1006);
    expect(FakeWebSocket.all).toHaveLength(1);
    vi.advanceTimersByTime(1_000);
    expect(FakeWebSocket.all).toHaveLength(2);

    FakeWebSocket.all[1]?.serverClose(1006);
    vi.advanceTimersByTime(2_000);
    expect(FakeWebSocket.all).toHaveLength(3);

    FakeWebSocket.all[2]?.serverClose(1006);
    vi.advanceTimersByTime(4_000);
    expect(FakeWebSocket.all).toHaveLength(4);
    expect(reasons).toEqual([]);
    socket.close();
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("asks refresh for a fresh grant before a reconnect and offers its token", async () => {
    vi.useFakeTimers();
    const grants = [
      "https://6f1c0f0e8a.slashinfra.dev/?si_access=jwt.fresh",
      "https://6f1c0f0e8a.slashinfra.dev/?si_access=jwt.newer",
    ];
    const { fetch } = recordingFetch(() => sse([EXIT]));
    const vm = Svm.fromGrant(GRANT, {
      fetch,
      WebSocket: fakeWebSocket(),
      refresh: async () =>
        grants.shift() ?? "https://6f1c0f0e8a.slashinfra.dev/?si_access=jwt.newest",
    });
    const socket = vm.terminalSocket();
    expect(FakeWebSocket.all[0]?.protocols).toEqual(["si.grant.jwt.token"]);

    FakeWebSocket.all[0]?.serverClose(1006);
    await advanceTimers(1_000);
    expect(FakeWebSocket.all[1]?.protocols).toEqual(["si.grant.jwt.fresh"]);

    // A terminal grant lives 15 minutes at most: the token of the first attempt is no longer the one a reconnect needs.
    FakeWebSocket.all[1]?.serverClose(1006);
    await advanceTimers(2_000);
    expect(FakeWebSocket.all[2]?.protocols).toEqual(["si.grant.jwt.newer"]);
    socket.close();
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("ends the socket when refresh fails or names another SVM", async () => {
    const cases: (() => Promise<string>)[] = [
      async () => {
        throw new Error("the page has no grant");
      },
      async () => "https://another.slashinfra.dev/?si_access=jwt.fresh",
      async () => "https://6f1c0f0e8a.slashinfra.dev/",
    ];
    for (const refresh of cases) {
      FakeWebSocket.all.length = 0;
      vi.useFakeTimers();
      const { fetch } = recordingFetch(() => sse([EXIT]));
      const socket = Svm.fromGrant(GRANT, {
        fetch,
        WebSocket: fakeWebSocket(),
        refresh,
      }).terminalSocket();
      const reasons: string[] = [];
      socket.onClose((reason) => {
        reasons.push(reason);
      });
      FakeWebSocket.all[0]?.serverClose(1006);
      await advanceTimers(1_000);
      expect(reasons).toEqual(["closed"]);
    }
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("gives up after 60 seconds without a connection", async () => {
    vi.useFakeTimers();
    const { vm } = browserVm();
    const socket = vm.terminalSocket();
    const reasons: string[] = [];
    socket.onClose((reason) => {
      reasons.push(reason);
    });

    const delays = [1_000, 2_000, 4_000, 8_000, 8_000, 8_000, 8_000, 8_000, 8_000, 8_000];
    for (const delay of delays) {
      FakeWebSocket.all.at(-1)?.serverClose(1006);
      vi.advanceTimersByTime(delay);
      if (reasons.length > 0) {
        break;
      }
    }

    expect(reasons).toEqual(["closed"]);
    const sockets = FakeWebSocket.all.length;
    vi.advanceTimersByTime(60_000);
    expect(FakeWebSocket.all).toHaveLength(sockets);
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("passes a text start failure to onData and closes with closed", async () => {
    const { vm } = browserVm();
    const socket = vm.terminalSocket();
    const data: Uint8Array[] = [];
    const reasons: string[] = [];
    socket.onData((bytes) => {
      data.push(bytes);
    });
    socket.onClose((reason) => {
      reasons.push(reason);
    });

    FakeWebSocket.all[0]?.message("boom (internal)\r\n");

    expect(data.map((bytes) => new TextDecoder().decode(bytes))).toEqual(["boom (internal)\r\n"]);
    expect(reasons).toEqual(["closed"]);

    vi.useFakeTimers();
    vi.advanceTimersByTime(60_000);
    expect(FakeWebSocket.all).toHaveLength(1);
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("passes binary output to onData", async () => {
    const { vm } = browserVm();
    const socket = vm.terminalSocket();
    const data: string[] = [];
    socket.onData((bytes) => {
      data.push(new TextDecoder().decode(bytes));
    });

    FakeWebSocket.all[0]?.message(new Uint8Array([104, 105]).buffer);

    expect(data).toEqual(["hi"]);
    socket.close();
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("refuses a program that is not an absolute path and an invalid resize", async () => {
    const { vm } = browserVm();

    expect(() => {
      vm.terminalSocket({ program: "bash" });
    }).toThrow(RangeError);

    const socket = vm.terminalSocket();
    expect(() => {
      socket.resize(0, 80);
    }).toThrow(RangeError);
    expect(() => {
      socket.resize(80, 65_536);
    }).toThrow(RangeError);
    socket.close();
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("stops delivering to listeners after they unsubscribe", async () => {
    const { vm } = browserVm();
    const socket = vm.terminalSocket();
    const data: string[] = [];
    const reasons: string[] = [];
    const offData = socket.onData((bytes) => {
      data.push(new TextDecoder().decode(bytes));
    });
    const offClose = socket.onClose((reason) => {
      reasons.push(reason);
    });

    offData();
    offClose();
    FakeWebSocket.all[0]?.message("late\r\n");

    expect(data).toEqual([]);
    expect(reasons).toEqual([]);
    socket.close();
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("accepts an ArrayBuffer view as binary output", async () => {
    const { vm } = browserVm();
    const socket = vm.terminalSocket();
    const data: Uint8Array[] = [];
    socket.onData((bytes) => {
      data.push(bytes);
    });

    FakeWebSocket.all[0]?.message(new Uint8Array([104, 105]));

    expect(data.map((bytes) => new TextDecoder().decode(bytes))).toEqual(["hi"]);
    socket.close();
  });
  vi.useRealTimers();
  FakeWebSocket.all.length = 0;
  await step("is inert when no WebSocket implementation is available", async () => {
    const previous = Object.getOwnPropertyDescriptor(globalThis, "WebSocket");
    Reflect.deleteProperty(globalThis, "WebSocket");
    try {
      const recorder = recordingFetch(() => sse([EXIT]));
      const vm = Svm.fromGrant(GRANT, { fetch: recorder.fetch });
      const socket = vm.terminalSocket();
      const reasons: string[] = [];
      socket.onClose((reason) => {
        reasons.push(reason);
      });

      socket.send("ls\r");
      expect(FakeWebSocket.all).toHaveLength(0);
      expect(reasons).toEqual([]);

      socket.close();
      socket.close();
    } finally {
      if (previous !== undefined) {
        Object.defineProperty(globalThis, "WebSocket", previous);
      }
    }
  });
  vi.useRealTimers();
}, 60_000);
