import { SlashinfraError } from "../errors.js";
import { type Query, type SvmClient } from "../transport.js";
import type { Exec, ExecEvent, ExecOptions, ExecResult } from "./types.js";

interface SseEvent {
  event: string;
  data: string;
}

export function createExec(client: SvmClient): Exec {
  const exec = (command: string | string[], options?: ExecOptions): Promise<ExecResult> =>
    collectExec(client, command, options);
  exec.stream = (command: string | string[], options?: ExecOptions): AsyncIterable<ExecEvent> =>
    streamExec(client, command, options);
  return exec;
}

export async function* readSse(body: ReadableStream<Uint8Array> | null): AsyncGenerator<SseEvent> {
  if (body === null) {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: "The API returned no stream body.",
    });
  }
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        break;
      }
      buffer = (buffer + decoder.decode(value, { stream: true })).replaceAll("\r\n", "\n");
      let index = buffer.indexOf("\n\n");
      while (index >= 0) {
        const block = buffer.slice(0, index);
        buffer = buffer.slice(index + 2);
        const event = parseBlock(block);
        if (event !== undefined) {
          yield event;
        }
        index = buffer.indexOf("\n\n");
      }
    }
    buffer += decoder.decode();
    buffer = buffer.replaceAll("\r\n", "\n");
    const last = parseBlock(buffer);
    if (last !== undefined) {
      yield last;
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

async function collectExec(
  client: SvmClient,
  command: string | string[],
  options: ExecOptions | undefined,
): Promise<ExecResult> {
  let stdout = "";
  let stderr = "";
  let exit: { exitCode: number; timedOut: boolean } | undefined;
  for await (const event of streamExec(client, command, options)) {
    if (event.type === "stdout") {
      stdout += event.data;
    } else if (event.type === "stderr") {
      stderr += event.data;
    } else {
      exit = { exitCode: event.exitCode, timedOut: event.timedOut };
    }
  }
  if (exit === undefined) {
    throw new SlashinfraError({
      status: 0,
      code: "stream_ended",
      summary: "The exec stream ended before its exit event.",
    });
  }
  return { ...exit, stdout, stderr };
}

async function* streamExec(
  client: SvmClient,
  command: string | string[],
  options: ExecOptions | undefined,
): AsyncGenerator<ExecEvent> {
  const request = buildRequest(client, command, options);
  const response = await client.send(request.url, request.init, {
    retry: false,
    signal: options?.signal,
    timeoutMs: undefined,
  });
  for await (const event of readSse(response.body)) {
    if (event.event === "stdout" || event.event === "stderr") {
      yield { type: event.event, data: decodeChunk(event.data) };
    } else if (event.event === "exit") {
      const exit = parseExit(event.data);
      yield { type: "exit", exitCode: exit.code, timedOut: exit.timed_out };
      return;
    }
  }
  throw new SlashinfraError({
    status: 0,
    code: "stream_ended",
    summary: "The exec stream ended before its exit event.",
  });
}

function buildRequest(
  client: SvmClient,
  command: string | string[],
  options: ExecOptions | undefined,
): { url: string; init: RequestInit } {
  const [program, args] = resolveCommand(command);
  const query: Query = { arg: args };
  if (options?.cwd !== undefined) {
    query.cwd = options.cwd;
  }
  if (options?.timeout !== undefined) {
    query.timeout = serverTimeout(options.timeout);
  }
  if (options?.user !== undefined) {
    query.user = options.user;
  }
  if (options?.env !== undefined) {
    const env = Object.entries(options.env).map(([key, value]) => `${key}=${value}`);
    if (env.length > 0) {
      query.env = env;
    }
  }
  const url = client.url(program, query);
  const init: RequestInit & { duplex?: "half" } = {
    method: "POST",
    headers: { Accept: "text/event-stream" },
  };
  if (options?.stdin !== undefined) {
    init.body = options.stdin;
    if (options.stdin instanceof ReadableStream) {
      init.duplex = "half";
    }
  }
  return { url, init };
}

function resolveCommand(command: string | string[]): [string, string[]] {
  if (typeof command === "string") {
    return ["/bin/bash", ["-c", command]];
  }
  const [program, ...args] = command;
  if (program === undefined) {
    throw new RangeError("exec needs a program.");
  }
  return program.startsWith("/") ? [program, args] : ["/usr/bin/env", command];
}

function serverTimeout(timeout: number): number {
  if (!Number.isFinite(timeout) || timeout < 1 || timeout > 30) {
    throw new RangeError("timeout must be 1 to 30 seconds; use jobs for longer work.");
  }
  return Math.ceil(timeout);
}

function parseBlock(block: string): SseEvent | undefined {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split("\n")) {
    if (line.startsWith("event:")) {
      event = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      data.push(line.slice(5).replace(/^ /u, ""));
    }
  }
  if (data.length === 0) {
    return undefined;
  }
  return { event, data: data.join("\n") };
}

function decodeChunk(data: string): string {
  let parsed: unknown;
  try {
    parsed = JSON.parse(data);
  } catch {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: "The exec stream carried invalid JSON.",
    });
  }
  if (typeof parsed === "string") {
    return parsed;
  }
  if (
    typeof parsed === "object" &&
    parsed !== null &&
    "encoding" in parsed &&
    parsed.encoding === "base64" &&
    "data" in parsed &&
    typeof parsed.data === "string"
  ) {
    return decodeBase64(parsed.data);
  }
  throw new SlashinfraError({
    status: 0,
    code: "invalid_response",
    summary: "The exec stream carried an invalid event.",
  });
}

function parseExit(data: string): { code: number; timed_out: boolean } {
  let parsed: unknown;
  try {
    parsed = JSON.parse(data);
  } catch {
    throw new SlashinfraError({
      status: 0,
      code: "invalid_response",
      summary: "The exec stream carried invalid JSON.",
    });
  }
  if (
    typeof parsed === "object" &&
    parsed !== null &&
    "code" in parsed &&
    typeof parsed.code === "number" &&
    "timed_out" in parsed &&
    typeof parsed.timed_out === "boolean"
  ) {
    return { code: parsed.code, timed_out: parsed.timed_out };
  }
  throw new SlashinfraError({
    status: 0,
    code: "invalid_response",
    summary: "The exec stream carried an invalid exit event.",
  });
}

function decodeBase64(data: string): string {
  const binary = atob(data);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.codePointAt(index) ?? 0;
  }
  return new TextDecoder().decode(bytes);
}
