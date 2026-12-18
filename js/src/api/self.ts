import type { ApiRequestOptions, HttpClient, HttpMethod, Query } from "../http.js";
import type { components } from "../generated/api.js";
import type { ApiCalls } from "../svm/shared.js";
import { withSignal } from "./shared.js";

export class Mailbox {
  readonly #api: ApiCalls;

  constructor(api: ApiCalls) {
    this.#api = api;
  }

  list(options?: { all?: boolean; limit?: number; signal?: AbortSignal }): Promise<MessageList> {
    const query: Query = {};
    if (options?.all !== undefined) {
      query.all = options.all;
    }
    if (options?.limit !== undefined) {
      query.limit = options.limit;
    }
    return this.#api.call<MessageList>("GET", this.#path(), {
      query,
      ...withSignal(options?.signal),
    });
  }

  get(id: string, options?: { signal?: AbortSignal }): Promise<Message> {
    return this.#api.call<Message>("GET", this.#path(id), {
      ...withSignal(options?.signal),
    });
  }

  async ack(id: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#api.call<void>("POST", `${this.#path(id)}/ack`, {
      ...withSignal(options?.signal),
    });
  }

  attachment(id: string, index: number, options?: { signal?: AbortSignal }): Promise<Uint8Array> {
    return this.#api.callBytes("GET", `${this.#path(id)}/attachments/${index}`, {
      ...withSignal(options?.signal),
    });
  }

  raw(id: string, options?: { signal?: AbortSignal }): Promise<Uint8Array> {
    return this.#api.callBytes("GET", `${this.#path(id)}/raw`, {
      ...withSignal(options?.signal),
    });
  }

  async reply(id: string, body: MessageReply, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#api.call<void>("POST", `${this.#path(id)}/reply`, {
      body,
      ...withSignal(options?.signal),
    });
  }

  #path(id?: string): string {
    const base = `/svms/${encodeURIComponent(this.#api.ref())}/messages`;
    return id === undefined ? base : `${base}/${encodeURIComponent(id)}`;
  }
}

function selfApi(client: HttpClient): ApiCalls {
  return {
    ref: () => "self",
    call<T>(method: HttpMethod, path: string, options?: ApiRequestOptions): Promise<T> {
      return client.call<T>(method, path, options);
    },
    callBytes(method: HttpMethod, path: string, options?: ApiRequestOptions): Promise<Uint8Array> {
      return client.callBytes(method, path, options);
    },
  };
}

/**
 * The inbox messages of the calling SVM, addressed by its own key.
 *
 * @example
 * const page = await si.self.messages.list();
 * console.log(page.messages[0]?.subject);
 */
export class SelfMessages {
  readonly #mailbox: Mailbox;

  /**
   * @internal
   */
  constructor(client: HttpClient) {
    this.#mailbox = new Mailbox(selfApi(client));
  }

  /**
   * List one page of the messages of the calling SVM.
   *
   * @example
   * const page = await si.self.messages.list({ all: true, limit: 10 });
   * console.log(page.messages.length);
   */
  list(options?: { all?: boolean; limit?: number; signal?: AbortSignal }): Promise<MessageList> {
    return this.#mailbox.list(options);
  }

  /**
   * Get one message of the calling SVM with its body.
   *
   * @example
   * const message = await si.self.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA");
   * console.log(message.subject);
   */
  get(id: string, options?: { signal?: AbortSignal }): Promise<Message> {
    return this.#mailbox.get(id, options);
  }

  /**
   * Acknowledge one message of the calling SVM.
   *
   * @example
   * await si.self.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA");
   */
  async ack(id: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#mailbox.ack(id, options);
  }

  /**
   * Get the bytes of one attachment of a message.
   *
   * @example
   * const bytes = await si.self.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0);
   * console.log(bytes.length);
   */
  attachment(id: string, index: number, options?: { signal?: AbortSignal }): Promise<Uint8Array> {
    return this.#mailbox.attachment(id, index, options);
  }

  /**
   * Get the stored raw object of a message as bytes.
   *
   * @example
   * const raw = await si.self.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA");
   * console.log(new TextDecoder().decode(raw));
   */
  raw(id: string, options?: { signal?: AbortSignal }): Promise<Uint8Array> {
    return this.#mailbox.raw(id, options);
  }

  /**
   * Reply to one Telegram message of the calling SVM.
   *
   * @example
   * await si.self.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", { text: "on it" });
   */
  async reply(id: string, body: MessageReply, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#mailbox.reply(id, body, options);
  }
}

/**
 * The calling SVM with its inbox, ports and permissions.
 *
 * @example
 * const detail = await si.self.get();
 * console.log(detail.id);
 */
export type SvmDetail = components["schemas"]["SvmDetail"];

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

  readonly #client: HttpClient;

  /**
   * @internal
   */
  constructor(client: HttpClient) {
    this.#client = client;
    this.messages = new SelfMessages(client);
  }

  /**
   * Return the calling SVM with its inbox, ports and permissions.
   *
   * @example
   * const detail = await si.self.get();
   * console.log(detail.permissions.length);
   */
  get(options?: { signal?: AbortSignal }): Promise<SvmDetail> {
    return this.#client.call<SvmDetail>("GET", "/svms/self", {
      ...withSignal(options?.signal),
    });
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
