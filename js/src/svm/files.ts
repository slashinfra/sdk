import { readSse } from "./exec.js";
import { SlashinfraError } from "../errors.js";
import type { SvmClient } from "../transport.js";
import type { FileEntry, FileHandle, FileWriteOptions, WatchEvent } from "./types.js";

/**
 * The files of one SVM.
 *
 * @example
 * const text = await vm.files.read("/home/user/notes.txt");
 * await vm.files.write("/home/user/notes.txt", "hello");
 */
export class Files {
  readonly #client: SvmClient;

  /**
   * @internal
   */
  constructor(client: SvmClient) {
    this.#client = client;
  }

  /**
   * Read a file as UTF-8 text.
   *
   * @example
   * const text = await vm.files.read("/home/user/app.py");
   */
  async read(path: string, options?: { signal?: AbortSignal }): Promise<string> {
    const response = await this.#request(path, { method: "GET" }, true, options?.signal);
    return response.text();
  }

  /**
   * Read a file as raw bytes.
   *
   * @example
   * const bytes = await vm.files.readBytes("/home/user/logo.png");
   */
  async readBytes(path: string, options?: { signal?: AbortSignal }): Promise<Uint8Array> {
    const response = await this.#request(path, { method: "GET" }, true, options?.signal);
    return new Uint8Array(await response.arrayBuffer());
  }

  /**
   * Read a file with its ETag and content type.
   *
   * @example
   * const file = await vm.files.get("/home/user/notes.txt");
   * console.log(file.etag, file.text());
   */
  async get(path: string, options?: { signal?: AbortSignal }): Promise<FileHandle> {
    const response = await this.#request(path, { method: "GET" }, true, options?.signal);
    const bytes = new Uint8Array(await response.arrayBuffer());
    return {
      path,
      etag: response.headers.get("etag"),
      contentType: response.headers.get("content-type") ?? "application/octet-stream",
      text: () => new TextDecoder().decode(bytes),
      bytes: () => bytes,
    };
  }

  /**
   * Write a file atomically, optionally under an ETag condition.
   *
   * @example
   * await vm.files.write("/home/user/notes.txt", "hello");
   * const file = await vm.files.get("/home/user/notes.txt");
   * if (file.etag !== null) await vm.files.write("/home/user/notes.txt", "world", { ifMatch: file.etag });
   */
  async write(path: string, data: BodyInit, options?: FileWriteOptions): Promise<void> {
    if (options?.ifMatch !== undefined && options.ifNoneMatch !== undefined) {
      throw new RangeError("Give ifMatch or ifNoneMatch, not both.");
    }
    const headers: Record<string, string> = { "Content-Type": "application/octet-stream" };
    if (options?.ifMatch !== undefined) {
      headers["If-Match"] = options.ifMatch;
    }
    if (options?.ifNoneMatch !== undefined) {
      headers["If-None-Match"] = options.ifNoneMatch;
    }
    const init: RequestInit & { duplex?: "half" } = { method: "PUT", headers, body: data };
    const retry = !(data instanceof ReadableStream);
    if (data instanceof ReadableStream) {
      init.duplex = "half";
    }
    await this.#request(path, init, retry, options?.signal);
  }

  /**
   * Upload a directory tree to an SVM, keeping modes and owners.
   *
   * @example
   * await vm.files.uploadDir("./site", "/home/user/site");
   */
  async uploadDir(
    local: string,
    remote: string,
    options?: { signal?: AbortSignal },
  ): Promise<void> {
    const directories = this.#client.local;
    if (directories === undefined) {
      throw new RangeError("uploadDir needs Node.js or Bun.");
    }
    if (!remote.startsWith("/")) {
      throw new RangeError("A file path must start with /.");
    }
    const archive = await directories.tar(local);
    await this.#client.send(
      this.#client.url(remote),
      {
        method: "PUT",
        headers: { "Content-Type": "application/x-tar" },
        body: toBody(archive),
      },
      { retry: false, signal: options?.signal },
    );
  }

  /**
   * Download a directory tree from an SVM, keeping modes and owners.
   *
   * @example
   * await vm.files.downloadDir("/home/user/out", "./out");
   */
  async downloadDir(
    remote: string,
    local: string,
    options?: { signal?: AbortSignal },
  ): Promise<void> {
    const directories = this.#client.local;
    if (directories === undefined) {
      throw new RangeError("downloadDir needs Node.js or Bun.");
    }
    if (!remote.startsWith("/")) {
      throw new RangeError("A file path must start with /.");
    }
    const response = await this.#client.send(
      this.#client.url(remote),
      { method: "GET", headers: { Accept: "application/x-tar" } },
      { retry: true, signal: options?.signal },
    );
    await directories.extract(local, new Uint8Array(await response.arrayBuffer()));
  }

  /**
   * List a directory.
   *
   * @example
   * for (const entry of await vm.files.list("/home/user")) console.log(entry.name);
   */
  async list(dir: string, options?: { signal?: AbortSignal }): Promise<FileEntry[]> {
    const response = await this.#request(
      dir,
      { method: "GET", headers: { Accept: "application/json" } },
      true,
      options?.signal,
    );
    const body: unknown = await response.json();
    if (!Array.isArray(body) || !body.every(isFileEntry)) {
      throw new SlashinfraError({
        status: 0,
        code: "invalid_response",
        summary: "The API returned an invalid directory listing.",
      });
    }
    return body;
  }

  /**
   * Watch a file or a directory tree for changes.
   *
   * @example
   * for await (const change of vm.files.watch("/home/user")) {
   *   console.log(change.path, change.kind);
   * }
   */
  watch(path: string, options?: { signal?: AbortSignal }): AsyncIterable<WatchEvent> {
    if (!path.startsWith("/")) {
      throw new RangeError("A file path must start with /.");
    }
    return this.#watch(path, options?.signal);
  }

  async *#watch(path: string, signal: AbortSignal | undefined): AsyncGenerator<WatchEvent> {
    const response = await this.#client.send(
      this.#client.url(path, { watch: "" }),
      { method: "GET", headers: { Accept: "text/event-stream" } },
      { retry: false, signal },
    );
    for await (const event of readSse(response.body)) {
      const parsed: unknown = parseJson(event.data);
      if (!isWatchEvent(parsed)) {
        throw new SlashinfraError({
          status: 0,
          code: "invalid_response",
          summary: "The API returned an invalid watch event.",
        });
      }
      yield parsed;
    }
  }

  #request(
    path: string,
    init: RequestInit,
    retry: boolean,
    signal: AbortSignal | undefined,
  ): Promise<Response> {
    if (!path.startsWith("/")) {
      throw new RangeError("A file path must start with /.");
    }
    return this.#client.send(this.#client.url(path), init, { retry, signal });
  }
}

function parseJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isFileEntry(value: unknown): value is FileEntry {
  return (
    isRecord(value) &&
    typeof value.name === "string" &&
    (value.type === "file" ||
      value.type === "dir" ||
      value.type === "symlink" ||
      value.type === "other") &&
    typeof value.size === "number" &&
    typeof value.mode === "number" &&
    typeof value.mtime === "number"
  );
}

function isWatchEvent(value: unknown): value is WatchEvent {
  return (
    isRecord(value) &&
    typeof value.path === "string" &&
    (value.kind === "created" ||
      value.kind === "modified" ||
      value.kind === "deleted" ||
      value.kind === "moved")
  );
}

function toBody(bytes: Uint8Array): ArrayBuffer {
  const copy = new Uint8Array(bytes.byteLength);
  copy.set(bytes);
  return copy.buffer;
}
