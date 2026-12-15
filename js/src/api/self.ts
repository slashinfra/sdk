import type { HttpClient, Query } from "../http.js";
import type { components } from "../generated/api.js";
import { withSignal } from "./shared.js";

/**
 * The inbox messages of the calling SVM, addressed by its own key.
 *
 * @example
 * const page = await si.self.messages.list();
 * console.log(page.messages[0]?.subject);
 */
export class SelfMessages {
  readonly #client: HttpClient;

  /**
   * @internal
   */
  constructor(client: HttpClient) {
    this.#client = client;
  }

  /**
   * List one page of the messages of the calling SVM.
   *
   * @example
   * const page = await si.self.messages.list({ all: true, limit: 10 });
   * console.log(page.messages.length);
   */
  list(options?: { all?: boolean; limit?: number; signal?: AbortSignal }): Promise<MessageList> {
    const query: Query = {};
    if (options?.all !== undefined) {
      query.all = options.all;
    }
    if (options?.limit !== undefined) {
      query.limit = options.limit;
    }
    return this.#client.call<MessageList>("GET", "/svms/self/messages", {
      query,
      ...withSignal(options?.signal),
    });
  }

  /**
   * Get one message of the calling SVM with its body.
   *
   * @example
   * const message = await si.self.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA");
   * console.log(message.subject);
   */
  get(id: string, options?: { signal?: AbortSignal }): Promise<Message> {
    return this.#client.call<Message>("GET", `/svms/self/messages/${encodeURIComponent(id)}`, {
      ...withSignal(options?.signal),
    });
  }

  /**
   * Acknowledge one message of the calling SVM.
   *
   * @example
   * await si.self.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA");
   */
  async ack(id: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("POST", `/svms/self/messages/${encodeURIComponent(id)}/ack`, {
      ...withSignal(options?.signal),
    });
  }

  /**
   * Get the bytes of one attachment of a message.
   *
   * @example
   * const bytes = await si.self.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0);
   * console.log(bytes.length);
   */
  attachment(id: string, index: number, options?: { signal?: AbortSignal }): Promise<Uint8Array> {
    return this.#client.callBytes(
      "GET",
      `/svms/self/messages/${encodeURIComponent(id)}/attachments/${index}`,
      { ...withSignal(options?.signal) },
    );
  }

  /**
   * Get the stored raw object of a message as bytes.
   *
   * @example
   * const raw = await si.self.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA");
   * console.log(new TextDecoder().decode(raw));
   */
  raw(id: string, options?: { signal?: AbortSignal }): Promise<Uint8Array> {
    return this.#client.callBytes("GET", `/svms/self/messages/${encodeURIComponent(id)}/raw`, {
      ...withSignal(options?.signal),
    });
  }

  /**
   * Reply to one Telegram message of the calling SVM.
   *
   * @example
   * await si.self.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", { text: "on it" });
   */
  async reply(id: string, body: MessageReply, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#client.call<void>("POST", `/svms/self/messages/${encodeURIComponent(id)}/reply`, {
      body,
      ...withSignal(options?.signal),
    });
  }
}

/**
 * The calling SVM itself, addressed by its own key.
 *
 * @example
 * const page = await si.self.messages.list();
 * console.log(page.messages.length);
 */
export class SelfResource {
  /** The inbox messages of the calling SVM. */
  readonly messages: SelfMessages;

  /**
   * @internal
   */
  constructor(client: HttpClient) {
    this.messages = new SelfMessages(client);
  }
}

/**
 * A message in the inbox of an SVM, with its body.
 *
 * @example
 * const message = await si.self.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA");
 * console.log(message.subject);
 */
export type Message = components["schemas"]["Message"];

/**
 * One attachment of a message, without its bytes.
 *
 * @example
 * const message = await si.self.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA");
 * console.log(message.attachments[0]?.name);
 */
export type MessageAttachment = components["schemas"]["MessageAttachment"];

/**
 * One page of the messages of the calling SVM.
 *
 * @example
 * const page = await si.self.messages.list();
 * console.log(page.messages.length);
 */
export type MessageList = components["schemas"]["MessageList"];

/**
 * The settings of `self.messages.reply`.
 *
 * @example
 * await si.self.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", { text: "on it" });
 */
export type MessageReply = components["schemas"]["MessageReply"];

/**
 * A summary of one message of an SVM, without its body.
 *
 * @example
 * const page = await si.self.messages.list();
 * console.log(page.messages[0]?.channel);
 */
export type MessageSummary = components["schemas"]["MessageSummary"];
