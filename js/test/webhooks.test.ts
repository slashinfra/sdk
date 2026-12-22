import { step } from "./helpers.js";
import { expect, it } from "vitest";

import { verifyWebhook, WebhookSignatureError } from "../src/index.js";

const SECRET = "whsec_test";
const BODY = '{"event":"message.received","message":{"id":"m_1"}}';
const FIX =
  "Verify with the secret returned when the webhook was set or last rotated, and the raw request body.";
const PREVENT =
  "Store the webhook secret when you set the webhook; rotate it with vm.inbox.webhook.rotate() if it leaks.";

async function signature(
  timestamp: number,
  body: string | Uint8Array = BODY,
  secret = SECRET,
): Promise<string> {
  const encoder = new TextEncoder();
  const prefix = encoder.encode(`${timestamp}.`);
  const bytes = typeof body === "string" ? encoder.encode(body) : body;
  const message = new Uint8Array(prefix.length + bytes.length);
  message.set(prefix);
  message.set(bytes, prefix.length);
  const key = await globalThis.crypto.subtle.importKey(
    "raw",
    encoder.encode(secret),
    { name: "HMAC", hash: "SHA-256" },
    false,
    ["sign"],
  );
  const digest = new Uint8Array(await globalThis.crypto.subtle.sign("HMAC", key, message));
  const hex = [...digest].map((byte) => byte.toString(16).padStart(2, "0")).join("");
  return `t=${timestamp},v1=${hex}`;
}

function now(): number {
  return Math.floor(Date.now() / 1000);
}

it("runs the webhook scenarios", async () => {
  await step("accepts a valid signature of text and bytes", async () => {
    const timestamp = now();
    await expect(verifyWebhook(BODY, await signature(timestamp), SECRET)).resolves.toBeUndefined();
    await expect(
      verifyWebhook(new TextEncoder().encode(BODY), await signature(timestamp), SECRET),
    ).resolves.toBeUndefined();
  });
  await step("raises a client signature error for a wrong secret", async () => {
    const caught = await verifyWebhook(
      BODY,
      await signature(now(), BODY, "whsec_other"),
      SECRET,
    ).catch((error: unknown) => error);

    expect(caught).toBeInstanceOf(WebhookSignatureError);
    expect(caught).toMatchObject({
      status: 0,
      code: "invalid_signature",
      summary: "The webhook signature does not match.",
      fix: FIX,
      prevent: PREVENT,
      docs: "https://slashinfra.com/docs/platform/email",
    });
  });
  await step("rejects a tampered body", async () => {
    await expect(verifyWebhook(`${BODY} `, await signature(now()), SECRET)).rejects.toMatchObject({
      code: "invalid_signature",
    });
  });
  await step("rejects a stale timestamp", async () => {
    await expect(verifyWebhook(BODY, await signature(now() - 400), SECRET)).rejects.toMatchObject({
      summary: "The webhook signature is older than the tolerance.",
    });
  });
  await step("rejects a future timestamp beyond the tolerance", async () => {
    await expect(verifyWebhook(BODY, await signature(now() + 400), SECRET)).rejects.toMatchObject({
      summary: "The webhook signature is older than the tolerance.",
    });
  });
  await step("takes a tolerance in seconds", async () => {
    const header = await signature(now() - 30);
    await expect(verifyWebhook(BODY, header, SECRET, { tolerance: 60 })).resolves.toBeUndefined();
    await expect(verifyWebhook(BODY, header, SECRET, { tolerance: 10 })).rejects.toMatchObject({
      code: "invalid_signature",
    });
  });
  await step("accepts any matching v1 value", async () => {
    const timestamp = now();
    const valid = (await signature(timestamp)).split("v1=")[1] ?? "";
    const header = `t=${timestamp},v1=${"0".repeat(64)},v1=${valid}`;
    await expect(verifyWebhook(BODY, header, SECRET)).resolves.toBeUndefined();
  });
  await step("treats a non-ASCII candidate as a mismatch", async () => {
    await expect(verifyWebhook(BODY, `t=${now()},v1=é`, SECRET)).rejects.toMatchObject({
      code: "invalid_signature",
    });
  });
  await step("ignores unknown header fields", async () => {
    const timestamp = now();
    const valid = (await signature(timestamp)).split("v1=")[1] ?? "";
    await expect(
      verifyWebhook(BODY, `t=${timestamp},v0=old,v1=${valid}`, SECRET),
    ).resolves.toBeUndefined();
  });
  for (const header of [
    "",
    "v1=abc",
    `t=${now()}`,
    "t=not-a-number,v1=abc",
    `t=${now()},v1=`,
    "junk",
  ]) {
    await step(["rejects the malformed header %j", JSON.stringify(header)].join(" "), async () => {
      await expect(verifyWebhook(BODY, header, SECRET)).rejects.toMatchObject({
        summary: "The webhook signature does not match.",
      });
    });
  }
}, 60_000);
