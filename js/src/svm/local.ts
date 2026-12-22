import { mkdir, readdir } from "node:fs/promises";
import { create, extract } from "tar";
import type { LocalDirectories } from "../transport.js";

export const nodeLocalDirectories: LocalDirectories = {
  tar,
  extract: extractTree,
};

async function tar(root: string): Promise<Uint8Array> {
  const children = (await readdir(root)).sort(); // eslint-disable-line unicorn/no-array-sort
  if (children.length === 0) {
    return new Uint8Array(1024);
  }
  const stream = create({ cwd: root }, children);
  const reader = stream.getReader();
  const chunks: Uint8Array[] = [];
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) {
        break;
      }
      chunks.push(value);
    }
  } finally {
    reader.releaseLock();
  }
  const size = chunks.reduce((total, chunk) => total + chunk.byteLength, 0);
  const out = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    out.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return out;
}

async function extractTree(root: string, data: Uint8Array): Promise<void> {
  await mkdir(root, { recursive: true });
  await extract({ input: data, cwd: root, strict: true });
}
