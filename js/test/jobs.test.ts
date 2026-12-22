import { expect, it } from "vitest";

import { NotFoundError, SlashinfraError } from "../src/index.js";
import { text, step } from "./helpers.js";
import { createVm } from "./helpers.js";

const HEADER = "JOB\tSTATE\tCODE\tPID\tCPU_S\tMEM_MIB\tSTARTED\tCOMMAND\n";

it("runs the jobs scenarios", async () => {
  await step("starts a job with a quiet start and returns its number", async () => {
    const { vm, requests } = await createVm(() => text("7\n"));

    const job = await vm.jobs.start("echo hi", { key: "build" });

    const url = new URL(requests[0]?.url ?? "");
    expect(job.id).toBe(7);
    expect(url.pathname).toBe("/usr/bin/job");
    expect(url.searchParams.getAll("arg")).toEqual(["-q", "--key", "build"]);
    expect(await requests[0]?.text()).toBe("echo hi");
  });
  await step("reports a job tool that did not start with its stderr", async () => {
    const { vm } = await createVm(() =>
      text("job: /bin/bash: No such file or directory\n", 200, { "x-exit-code": "127" }),
    );

    let caught: unknown;
    try {
      await vm.jobs.start("echo hi");
    } catch (error) {
      caught = error;
    }

    expect(caught).toBeInstanceOf(SlashinfraError);
    expect(caught).toMatchObject({
      status: 0,
      code: "invalid_response",
      summary: "job: /bin/bash: No such file or directory",
    });

    const missingCwd = await createVm(() =>
      text("svm: cd: /missing: No such file or directory\n", 422, {
        "x-si-error": "cwd_not_found",
      }),
    );
    await expect(missingCwd.vm.jobs.start("echo hi", { cwd: "/missing" })).rejects.toMatchObject({
      status: 422,
      code: "cwd_not_found",
    });
  });
  await step("starts a job from an argv list without a script body", async () => {
    const { vm, requests } = await createVm(() => text("8\n"));

    const job = await vm.jobs.start(["npm", "run", "build"], { key: "build" });

    const url = new URL(requests[0]?.url ?? "");
    expect(job.id).toBe(8);
    expect(url.pathname).toBe("/usr/bin/job");
    expect(url.searchParams.getAll("arg")).toEqual(["-q", "--key", "build", "npm", "run", "build"]);
    expect(await requests[0]?.text()).toBe("");
  });
  await step("rejects an empty argv before a request", async () => {
    const { vm, requests } = await createVm(() => text("8\n"));

    await expect(vm.jobs.start([])).rejects.toBeInstanceOf(RangeError);
    expect(requests).toHaveLength(0);
  });
  await step("lists jobs from the tab-separated answer", async () => {
    const { vm, requests } = await createVm(() =>
      text(
        HEADER +
          "7\texited\t0\t-\t1.20\t10.5\t2026-12-10T10:00:00Z\techo\thi\n" +
          "8\trunning\t-\t42\t0.10\t3.2\t2026-12-10T10:01:00Z\tmake test\n",
      ),
    );

    const jobs = await vm.jobs.list();

    expect(jobs).toEqual([
      {
        id: 7,
        state: "exited",
        exitCode: 0,
        pid: null,
        cpuSeconds: 1.2,
        memoryMib: 10.5,
        started: "2026-12-10T10:00:00Z",
        command: "echo\thi",
      },
      {
        id: 8,
        state: "running",
        exitCode: null,
        pid: 42,
        cpuSeconds: 0.1,
        memoryMib: 3.2,
        started: "2026-12-10T10:01:00Z",
        command: "make test",
      },
    ]);
    expect(new URL(requests[0]?.url ?? "").searchParams.getAll("arg")).toEqual(["ls"]);
  });
  await step("gets one job and parses its wait, logs and kill", async () => {
    const replies = [
      text(HEADER + "7\texited\t0\t-\t1\t2\t2026-12-10T10:00:00Z\tmake\n"),
      text("job 7 exited: code 0, 1.2s\n"),
      text("line one\nline two\n"),
      text("job 7 already exited: code 0\n"),
    ];
    const { vm, requests } = await createVm((_request, index) => replies[index] ?? text(""));

    const job = await vm.jobs.get(7);
    const result = await job.wait();
    const logs = await job.logs();
    await job.kill();

    expect(job.id).toBe(7);
    expect(result).toEqual({ exitCode: 0, state: "exited" });
    expect(logs).toBe("line one\nline two\n");
    expect(requests[0]?.url).toContain("/usr/bin/job?arg=ls&arg=7");
    expect(requests[1]?.url).toContain("/usr/bin/job?arg=wait&arg=7&timeout=25");
    expect(requests[2]?.url).toBe("https://6f1c0f0e8a.slashinfra.dev/var/log/jobs/7.log");
    expect(requests[3]?.url).toContain("/usr/bin/job?arg=kill&arg=7");
  });
  await step("repeats a bounded wait while the server answers X-Timeout", async () => {
    const { vm, requests } = await createVm((_request, index) => {
      if (index === 0) {
        return text("7\n");
      }
      if (index === 1) {
        return text("", 200, { "x-timeout": "1", "x-exit-code": "124" });
      }
      return text("job 7 killed: code 137, out of memory\n");
    });

    const job = await vm.jobs.start("true");
    const result = await job.wait();

    expect(result).toEqual({ exitCode: 137, state: "oom" });
    expect(requests).toHaveLength(3);
  });
  await step("raises NotFoundError when a job is missing", async () => {
    const missing = await createVm(() => text("job: no job 7\n", 200, { "x-exit-code": "127" }));
    await expect(missing.vm.jobs.get(7)).rejects.toBeInstanceOf(NotFoundError);

    const killed = await createVm((_request, index) =>
      index === 0 ? text("7\n") : text("job: no job 7\n", 200, { "x-exit-code": "127" }),
    );
    const job = await killed.vm.jobs.start("true");
    await expect(job.kill()).rejects.toBeInstanceOf(NotFoundError);
  });
  await step("returns the running state when the wait's own deadline passes", async () => {
    const { vm } = await createVm((_request, index) =>
      index === 0 ? text("7\n") : text("", 200, { "x-timeout": "1", "x-exit-code": "124" }),
    );
    const job = await vm.jobs.start("true");
    const result = await job.wait({ timeout: 0.001 });
    expect(result).toEqual({ exitCode: null, state: "running" });
  });
  await step("runs a job to completion and returns its exit code and logs", async () => {
    const { vm, requests } = await createVm((_request, index) => {
      if (index === 0) {
        return text("7\n");
      }
      if (index === 1) {
        return text("job 7 exited: code 0, 1.2s\n");
      }
      return text("build ok\n");
    });

    const result = await vm.jobs.run("make test", { timeout: 60 });

    expect(result).toEqual({ exitCode: 0, logs: "build ok\n" });
    expect(requests).toHaveLength(3);
    expect(new URL(requests[0]?.url ?? "").searchParams.getAll("arg")).toEqual(["-q"]);
    expect(await requests[0]?.text()).toBe("make test");
    expect(requests[1]?.url).toContain("/usr/bin/job?arg=wait&arg=7&timeout=30");
    expect(requests[2]?.url).toBe("https://6f1c0f0e8a.slashinfra.dev/var/log/jobs/7.log");
  });
  await step(
    "returns a null exit code and the logs so far when the timeout ends the wait",
    async () => {
      const { vm } = await createVm((request) => {
        if (request.url.includes("/var/log/jobs/")) {
          return text("partial\n");
        }
        if (request.url.includes("arg=wait")) {
          return text("", 200, { "x-timeout": "1", "x-exit-code": "124" });
        }
        return text("7\n");
      });

      const result = await vm.jobs.run("sleep 60", { timeout: 0.05 });

      expect(result).toEqual({ exitCode: null, logs: "partial\n" });
    },
  );
  await step(
    "returns the running state before a wait request once the deadline has passed",
    async () => {
      const { vm, requests } = await createVm((_request, index) =>
        index === 0 ? text("7\n") : text("job 7 exited: code 0, 1.2s\n"),
      );

      const job = await vm.jobs.start("true");
      const result = await job.wait({ timeout: 0 });

      expect(result).toEqual({ exitCode: null, state: "running" });
      expect(requests).toHaveLength(1);
    },
  );
}, 60_000);
