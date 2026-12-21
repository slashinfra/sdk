import {
  chmod,
  chown,
  lstat,
  mkdir,
  readFile,
  readdir,
  readlink,
  symlink,
  writeFile,
} from "node:fs/promises";
import { join, relative, resolve, sep } from "node:path";

const BLOCK = 512;
const encoder = new TextEncoder();
const decoder = new TextDecoder();

/** The local filesystem side of `files.uploadDir` and `files.downloadDir`. */
export interface LocalDirectories {
  tar(path: string): Promise<Uint8Array>;
  extract(path: string, data: Uint8Array): Promise<void>;
}

export const nodeLocalDirectories: LocalDirectories = {
  tar,
  extract,
};

async function tar(root: string): Promise<Uint8Array> {
  const base = resolve(root);
  const entries: Uint8Array[] = [];
  async function visit(path: string): Promise<void> {
    const stats = await lstat(path);
    const name = relative(base, path).split(sep).join("/");
    if (stats.isDirectory()) {
      entries.push(header(`${name}/`, stats, 0, "5"));
      const children = await readdir(path);
      children.sort(); // eslint-disable-line unicorn/no-array-sort
      for (const child of children) {
        await visit(join(path, child));
      }
      return;
    }
    if (stats.isSymbolicLink()) {
      const target = await readlink(path);
      entries.push(header(name, stats, 0, "2", target));
      return;
    }
    if (stats.isFile()) {
      const content = new Uint8Array(await readFile(path));
      entries.push(
        header(name, stats, content.byteLength, "0"),
        content,
        padding(content.byteLength),
      );
    }
  }
  const children = await readdir(base);
  children.sort(); // eslint-disable-line unicorn/no-array-sort
  for (const child of children) {
    await visit(join(base, child));
  }
  entries.push(new Uint8Array(BLOCK * 2));
  return concat(entries);
}

function header(
  name: string,
  stats: { mode: number; uid: number; gid: number; mtimeMs: number },
  size: number,
  type: string,
  link = "",
): Uint8Array {
  const out = new Uint8Array(BLOCK);
  put(out, 0, 100, name);
  put(out, 100, 8, octal(stats.mode & 0o7777, 7));
  put(out, 108, 8, octal(stats.uid, 7));
  put(out, 116, 8, octal(stats.gid, 7));
  put(out, 124, 12, octal(size, 11));
  put(out, 136, 12, octal(Math.floor(stats.mtimeMs / 1000), 11));
  out.fill(0x20, 148, 156);
  out[156] = type.codePointAt(0) ?? 0;
  if (link !== "") {
    put(out, 157, 100, link);
  }
  put(out, 257, 6, "ustar");
  out[263] = 0x30;
  out[264] = 0x30;
  let checksum = 0;
  for (const byte of out) {
    checksum += byte;
  }
  put(out, 148, 8, `${checksum.toString(8).padStart(6, "0")}\0 `);
  return out;
}

function octal(value: number, width: number): string {
  return `${Math.max(0, Math.floor(value)).toString(8).padStart(width, "0")}\0`;
}

function put(out: Uint8Array, offset: number, length: number, value: string): void {
  const bytes = encoder.encode(value);
  out.set(bytes.slice(0, length - 1), offset);
}

function padding(length: number): Uint8Array {
  const rest = length % BLOCK;
  return new Uint8Array(rest === 0 ? 0 : BLOCK - rest);
}

function concat(parts: Uint8Array[]): Uint8Array {
  const size = parts.reduce((total, part) => total + part.byteLength, 0);
  const out = new Uint8Array(size);
  let offset = 0;
  for (const part of parts) {
    out.set(part, offset);
    offset += part.byteLength;
  }
  return out;
}

function readText(data: Uint8Array, offset: number, length: number): string {
  let end = offset;
  while (end < offset + length && data[end] !== 0) {
    end += 1;
  }
  return decoder.decode(data.subarray(offset, end));
}

function readNumber(data: Uint8Array, offset: number, length: number): number {
  const text = readText(data, offset, length).trim();
  return text === "" ? 0 : Number.parseInt(text, 8);
}

async function extract(root: string, data: Uint8Array): Promise<void> {
  const base = resolve(root);
  await mkdir(base, { recursive: true });
  let offset = 0;
  while (offset + BLOCK <= data.byteLength) {
    const block = data.subarray(offset, offset + BLOCK);
    if (block.every((byte) => byte === 0)) {
      return;
    }
    const name = readText(block, 0, 100);
    const prefix = readText(block, 345, 155);
    const pathName = prefix === "" ? name : `${prefix}/${name}`;
    const mode = readNumber(block, 100, 8);
    const uid = readNumber(block, 108, 8);
    const gid = readNumber(block, 116, 8);
    const size = readNumber(block, 124, 12);
    const type = String.fromCodePoint(block[156] ?? 0);
    offset += BLOCK;
    const content = data.subarray(offset, offset + size);
    offset += Math.ceil(size / BLOCK) * BLOCK;
    const clean = pathName.replace(/^\.?\//u, "");
    if (clean === "" || clean === ".") {
      continue;
    }
    const target = resolve(base, clean);
    if (target !== base && !target.startsWith(base + sep)) {
      throw new RangeError(`Archive entry ${pathName} leaves the destination.`);
    }
    if (type === "5") {
      await mkdir(target, { recursive: true });
      if (mode !== 0) await chmod(target, mode);
      await restoreOwner(target, uid, gid);
    } else if (type === "2") {
      await mkdir(resolve(target, ".."), { recursive: true });
      await symlink(readText(block, 157, 100), target);
      await restoreOwner(target, uid, gid);
    } else if (type === "0" || type === "\0" || type === "x" || type === "g") {
      if (type === "x" || type === "g") {
        continue;
      }
      await mkdir(resolve(target, ".."), { recursive: true });
      await writeFile(target, content);
      if (mode !== 0) await chmod(target, mode);
      await restoreOwner(target, uid, gid);
    }
  }
}

async function restoreOwner(path: string, uid: number, gid: number): Promise<void> {
  if (typeof process.getuid === "function" && process.getuid() === 0) {
    await chown(path, uid, gid);
  }
}
