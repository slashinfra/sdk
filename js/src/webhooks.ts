import { SlashinfraError } from "./errors.js";

const DEFAULT_TOLERANCE_S = 300;

/**
 * A webhook delivery whose signature does not match, or is older than the
 * tolerance.
 *
 * @example
 * try {
 *   await verifyWebhook(body, signature, secret);
 * } catch (error) {
 *   if (error instanceof WebhookSignatureError) console.log(error.code);
 * }
 */
export class WebhookSignatureError extends SlashinfraError {}

/**
 * Verify the `X-Slashinfra-Signature` of an inbox webhook delivery.
 *
 * The signature is the hex HMAC-SHA256 of `<unix seconds>.<raw body>`, keyed
 * with the webhook secret; each `v1` value of the header may match. A
 * timestamp further than `tolerance` from now is refused, so a captured
 * delivery cannot be replayed.
 *
 * @example
 * const body = await request.text();
 * await verifyWebhook(body, request.headers.get("x-slashinfra-signature") ?? "", secret);
 */
export async function verifyWebhook(
  body: string | Uint8Array,
  signature: string,
  secret: string,
  options?: { tolerance?: number },
): Promise<void> {
  const parsed = parseSignature(signature);
  if (parsed === undefined) {
    throw signatureError("The webhook signature does not match.");
  }
  const tolerance = options?.tolerance ?? DEFAULT_TOLERANCE_S;
  if (Math.abs(Date.now() / 1000 - parsed.timestamp) > tolerance) {
    throw signatureError("The webhook signature is older than the tolerance.");
  }
  const encoder = new TextEncoder();
  const prefix = encoder.encode(`${parsed.timestamp}.`);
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
  const expected = hexOf(digest);
  let matched = false;
  for (const candidate of parsed.candidates) {
    matched = constantTimeEqual(expected, candidate) || matched;
  }
  if (!matched) {
    throw signatureError("The webhook signature does not match.");
  }
}

function parseSignature(
  signature: string,
): { timestamp: number; candidates: string[] } | undefined {
  let timestamp: number | undefined;
  const candidates: string[] = [];
  for (const part of signature.split(",")) {
    const separator = part.indexOf("=");
    if (separator < 0) {
      continue;
    }
    const key = part.slice(0, separator).trim();
    const value = part.slice(separator + 1).trim();
    if (key === "t") {
      if (!/^\d+$/u.test(value)) {
        return undefined;
      }
      const parsed = Number(value);
      if (!Number.isSafeInteger(parsed)) {
        return undefined;
      }
      timestamp = parsed;
    } else if (key === "v1" && value.length > 0) {
      candidates.push(value);
    }
  }
  return timestamp === undefined || candidates.length === 0 ? undefined : { timestamp, candidates };
}

function hexOf(bytes: Uint8Array): string {
  let hex = "";
  for (const byte of bytes) {
    hex += byte.toString(16).padStart(2, "0");
  }
  return hex;
}

function constantTimeEqual(expected: string, candidate: string): boolean {
  if (candidate.length !== expected.length) {
    return false;
  }
  let difference = 0;
  for (let index = 0; index < expected.length; index += 1) {
    difference |= (expected.codePointAt(index) ?? 0) ^ (candidate.codePointAt(index) ?? 0);
  }
  return difference === 0;
}

function signatureError(summary: string): WebhookSignatureError {
  return new WebhookSignatureError({ status: 0, code: "invalid_signature", summary });
}
