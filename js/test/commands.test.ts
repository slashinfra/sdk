import { expect, it } from "vitest";

import { Slashinfra } from "../src/index.js";
import { json, recordingFetch, step } from "./helpers.js";

function shape(request: Request): string {
  return `${request.method} ${new URL(request.url).pathname}`;
}

it("runs the commands scenarios", async () => {
  await step("calls every command method with the project and timeout_s", async () => {
    const recorder = recordingFetch((request) => {
      const path = new URL(request.url).pathname;
      if (path === "/exec") {
        return json({
          results: [
            {
              svm: "build-1",
              id: "6f1c0f0e8a",
              exit_code: 0,
              stdout: "hi\n",
              stderr: "",
              truncated: false,
              timed_out: false,
            },
          ],
        });
      }
      if (path === "/jobs") {
        return json({ results: [{ svm: "build-1", id: "6f1c0f0e8a", state: "started", job: 7 }] });
      }
      if (path === "/jobs/wait") {
        return json({
          results: [
            {
              svm: "build-1",
              id: "6f1c0f0e8a",
              job: 7,
              state: "exited",
              exit_code: 0,
              log: "done\n",
              truncated: false,
            },
          ],
        });
      }
      if (path === "/jobs/stop") {
        return json({ results: [{ svm: "build-1", id: "6f1c0f0e8a", job: 7, stopped: true }] });
      }
      if (path === "/files/read") {
        return json({
          svm: "build-1",
          id: "6f1c0f0e8a",
          path: "/home/user/notes.txt",
          content: "hello",
          encoding: "utf8",
          size: 5,
          truncated: false,
        });
      }
      return json({
        results: [{ svm: "build-1", id: "6f1c0f0e8a", path: "/home/user/notes.txt", size: 5 }],
      });
    });
    const si = new Slashinfra({
      apiKey: "si_key_test.secret",
      project: "staging",
      baseUrl: "https://api.test",
      fetch: recorder.fetch,
    });

    const executed = await si.commands.exec({
      svms: ["build-1"],
      script: "echo hi",
      cwd: "/home/user",
      env: { DEBUG: "1" },
      timeout: 5,
    });
    const started = await si.commands.startJobs({
      svms: ["build-1"],
      script: "make test",
      cwd: "/home/user/app",
      env: { DEBUG: "1" },
    });
    const waited = await si.commands.waitJobs({
      jobs: [{ svm: "build-1", job: 7 }],
      project: "other",
      timeout: 0,
    });
    const stopped = await si.commands.stopJobs({ jobs: [{ svm: "build-1", job: 7 }] });
    const read = await si.commands.readFile({ svm: "build-1", path: "/home/user/notes.txt" });
    const written = await si.commands.writeFiles({
      svms: ["build-1"],
      path: "/home/user/notes.txt",
      content: "aGVsbG8=",
      encoding: "base64",
    });

    expect(executed.results[0]).toMatchObject({ exit_code: 0, stdout: "hi\n" });
    expect(started.results[0]).toMatchObject({ state: "started", job: 7 });
    expect(waited.results[0]).toMatchObject({ state: "exited", log: "done\n" });
    expect(stopped.results[0]).toMatchObject({ stopped: true });
    expect(read).toMatchObject({ content: "hello", encoding: "utf8", size: 5 });
    expect(written.results[0]).toMatchObject({ size: 5 });
    expect(recorder.requests.map(shape)).toEqual([
      "POST /exec",
      "POST /jobs",
      "POST /jobs/wait",
      "POST /jobs/stop",
      "POST /files/read",
      "POST /files/write",
    ]);
    expect(await recorder.requests[0]?.json()).toEqual({
      svms: ["build-1"],
      script: "echo hi",
      project: "staging",
      cwd: "/home/user",
      env: { DEBUG: "1" },
      timeout_s: 5,
    });
    expect(await recorder.requests[1]?.json()).toEqual({
      svms: ["build-1"],
      script: "make test",
      project: "staging",
      cwd: "/home/user/app",
      env: { DEBUG: "1" },
    });
    expect(await recorder.requests[2]?.json()).toEqual({
      jobs: [{ svm: "build-1", job: 7 }],
      project: "other",
      timeout_s: 0,
    });
    expect(await recorder.requests[3]?.json()).toEqual({
      jobs: [{ svm: "build-1", job: 7 }],
      project: "staging",
    });
    expect(await recorder.requests[4]?.json()).toEqual({
      svm: "build-1",
      path: "/home/user/notes.txt",
      project: "staging",
    });
    expect(await recorder.requests[5]?.json()).toEqual({
      svms: ["build-1"],
      path: "/home/user/notes.txt",
      content: "aGVsbG8=",
      project: "staging",
      encoding: "base64",
    });
  });
}, 60_000);
