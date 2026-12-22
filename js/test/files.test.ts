import { expect, it } from "vitest";

import { PreconditionFailedError, SlashinfraError } from "../src/index.js";
import { createVm, empty, json, sse, text, step } from "./helpers.js";

it("runs the files scenarios", async () => {
  await step("reads text and bytes from the SVM host", async () => {
    const { vm, requests } = await createVm((request) =>
      request.url.includes("bytes")
        ? new Response(new Uint8Array([0, 1, 255]), {
            status: 200,
            headers: { "content-type": "application/octet-stream" },
          })
        : text("hello"),
    );

    const content = await vm.files.read("/home/user/notes.txt");
    const bytes = await vm.files.readBytes("/home/user/bytes.bin");

    expect(content).toBe("hello");
    expect(Array.from(bytes)).toEqual([0, 1, 255]);
    expect(requests[0]?.url).toBe("https://6f1c0f0e8a.slashinfra.dev/home/user/notes.txt");
    expect(requests[0]?.method).toBe("GET");
    expect(requests[1]?.url).toBe("https://6f1c0f0e8a.slashinfra.dev/home/user/bytes.bin");
  });
  await step("gets a file with its ETag and content type", async () => {
    const { vm } = await createVm(() =>
      text("hello", 200, {
        etag: 'W/"1234-5-1720000000000000000"',
        "content-type": "text/plain; charset=utf-8",
      }),
    );

    const file = await vm.files.get("/home/user/notes.txt");

    expect(file.path).toBe("/home/user/notes.txt");
    expect(file.etag).toBe('W/"1234-5-1720000000000000000"');
    expect(file.contentType).toBe("text/plain; charset=utf-8");
    expect(file.text()).toBe("hello");
    expect(Array.from(file.bytes())).toEqual(Array.from(new TextEncoder().encode("hello")));
  });
  await step("writes files atomically with If-Match and If-None-Match", async () => {
    const { vm, requests } = await createVm((_request, index) => empty(index === 0 ? 204 : 201));

    await vm.files.write("/home/user/notes.txt", "new", { ifMatch: 'W/"1"' });
    await vm.files.write("/home/user/new.txt", new Uint8Array([1, 2]), { ifNoneMatch: "*" });

    expect(requests[0]?.method).toBe("PUT");
    expect(requests[0]?.headers.get("if-match")).toBe('W/"1"');
    expect(await requests[0]?.text()).toBe("new");
    expect(requests[1]?.headers.get("if-none-match")).toBe("*");
  });
  await step("maps a failed precondition to PreconditionFailedError", async () => {
    const { vm } = await createVm(() => empty(412));

    let caught: unknown;
    try {
      await vm.files.write("/home/user/notes.txt", "new", { ifMatch: 'W/"old"' });
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(PreconditionFailedError);
    expect(caught).toMatchObject({ status: 412, code: "precondition_failed" });
  });
  await step("lists a directory as JSON entries", async () => {
    const entries = [
      { name: "app.py", type: "file", size: 12, mode: 420, mtime: 1767225600 },
      { name: "src", type: "dir", size: 4096, mode: 493, mtime: 1767225601 },
    ];
    const { vm, requests } = await createVm(() => json(entries));

    const listing = await vm.files.list("/home/user");

    expect(listing).toEqual(entries);
    expect(requests[0]?.headers.get("accept")).toBe("application/json");
  });
  await step("rejects a relative path before a request", async () => {
    const { vm, requests } = await createVm(() => text("unused"));

    await expect(vm.files.read("home/user/notes.txt")).rejects.toBeInstanceOf(RangeError);
    expect(requests).toHaveLength(0);
  });
  await step("streams watch events across chunk boundaries", async () => {
    const { vm, requests } = await createVm(() =>
      sse([
        'data: {"path":"/home/user/a.tx',
        't","kind":"modified"}\n\n',
        'data: {"path":"/home/user/new.txt","kind":"created"}\n\n',
      ]),
    );

    const events = [];
    for await (const event of vm.files.watch("/home/user")) {
      events.push(event);
    }

    expect(events).toEqual([
      { path: "/home/user/a.txt", kind: "modified" },
      { path: "/home/user/new.txt", kind: "created" },
    ]);
    expect(new URL(requests[0]?.url ?? "").searchParams.has("watch")).toBe(true);
    expect(requests[0]?.headers.get("accept")).toBe("text/event-stream");
  });
  await step("retries a watch refused with a 429 before it starts, but not a 503", async () => {
    let calls = 0;
    const retried = await createVm(() => {
      calls += 1;
      if (calls === 1) {
        return text("this computer is busy; try again soon", 429, {
          "retry-after": "0",
          "x-si-error": "too_many_requests",
        });
      }
      return sse(['data: {"path":"/home/user/a.txt","kind":"modified"}\n\n']);
    });
    const events = [];
    for await (const event of retried.vm.files.watch("/home/user")) {
      events.push(event);
    }
    expect(events).toEqual([{ path: "/home/user/a.txt", kind: "modified" }]);
    expect(retried.requests).toHaveLength(2);

    const { vm, requests } = await createVm(() => text("busy", 503, { "retry-after": "0" }));
    const refused = [];
    let caught: unknown;
    try {
      for await (const event of vm.files.watch("/home/user")) {
        refused.push(event);
      }
    } catch (error) {
      caught = error;
    }
    expect(refused).toHaveLength(0);
    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(requests).toHaveLength(1);
  });
  await step("refuses two conditions at once and a relative watch path", async () => {
    const { vm } = await createVm(() => empty(204));

    await expect(
      vm.files.write("/home/user/a.txt", "x", { ifMatch: "1", ifNoneMatch: "*" }),
    ).rejects.toBeInstanceOf(RangeError);
    expect(() => vm.files.watch("home/user")).toThrow(RangeError);
  });
  await step("streams a ReadableStream body and rejects an invalid directory listing", async () => {
    const { vm, requests } = await createVm((request) => {
      if (request.method === "PUT") {
        return empty(204);
      }
      return json({ not: "a listing" });
    });
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(new TextEncoder().encode("hello"));
        controller.close();
      },
    });

    await vm.files.write("/home/user/stream.txt", body);

    expect(requests[0]?.body).not.toBeNull();
    await expect(vm.files.list("/home/user")).rejects.toMatchObject({
      status: 0,
      code: "invalid_response",
    });
  });
}, 60_000);
