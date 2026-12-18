import type { components } from "../generated/api.js";
import { Mailbox } from "../api/self.js";
import type { Message, MessageList, MessageReply } from "../api/self.js";
import type { ApiCalls } from "./shared.js";

/**
 * The Telegram users whose messages reach the inbox of one SVM.
 *
 * @example
 * const status = await vm.inbox.telegram.users.set({ allowed_users: ["123456789"] });
 * console.log(status.allowed_users);
 */
export class SvmInboxTelegramUsers {
  readonly #api: ApiCalls;

  /**
   * @internal
   */
  constructor(api: ApiCalls) {
    this.#api = api;
  }

  /**
   * Set the Telegram users that may write to the inbox.
   *
   * @example
   * const status = await vm.inbox.telegram.users.set({ allowed_users: ["123456789"] });
   * console.log(status.connected);
   */
  async set(body: TelegramUsersSet, options?: { signal?: AbortSignal }): Promise<TelegramStatus> {
    return this.#api.call<TelegramStatus>(
      "PUT",
      `/svms/${encodeURIComponent(this.#ref())}/inbox/telegram/users`,
      { body, ...options },
    );
  }

  #ref(): string {
    return this.#api.ref();
  }
}

/**
 * The Telegram bot of one SVM.
 *
 * @example
 * const connected = await vm.inbox.telegram.set({ bot_token: "123456:ABC" });
 * console.log(connected.pair_code);
 */
export class SvmInboxTelegram {
  /** The Telegram users of the bot. */
  readonly users: SvmInboxTelegramUsers;

  readonly #api: ApiCalls;

  /**
   * @internal
   */
  constructor(api: ApiCalls) {
    this.#api = api;
    this.users = new SvmInboxTelegramUsers(api);
  }

  /**
   * Connect a Telegram bot to the inbox.
   *
   * @example
   * const connected = await vm.inbox.telegram.set({ bot_token: "123456:ABC" });
   * console.log(connected.bot_username);
   */
  async set(body: TelegramConnect, options?: { signal?: AbortSignal }): Promise<TelegramConnected> {
    return this.#api.call<TelegramConnected>(
      "PUT",
      `/svms/${encodeURIComponent(this.#ref())}/inbox/telegram`,
      { body, ...options },
    );
  }

  /**
   * Disconnect the Telegram bot of the inbox.
   *
   * @example
   * await vm.inbox.telegram.delete();
   */
  async delete(options?: { signal?: AbortSignal }): Promise<void> {
    await this.#api.call<void>(
      "DELETE",
      `/svms/${encodeURIComponent(this.#ref())}/inbox/telegram`,
      { ...options },
    );
  }

  /**
   * Mint a pairing code for the Telegram bot.
   *
   * @example
   * const pair = await vm.inbox.telegram.pair();
   * console.log(pair.pair_code);
   */
  async pair(options?: { signal?: AbortSignal }): Promise<TelegramPairCode> {
    return this.#api.call<TelegramPairCode>(
      "POST",
      `/svms/${encodeURIComponent(this.#ref())}/inbox/telegram/pair`,
      { ...options },
    );
  }

  #ref(): string {
    return this.#api.ref();
  }
}

/**
 * The signed webhook of the inbox of one SVM.
 *
 * @example
 * const inbox = await vm.inbox.webhook.rotate();
 * console.log(inbox.webhook_url);
 */
export class SvmInboxWebhook {
  readonly #api: ApiCalls;

  /**
   * @internal
   */
  constructor(api: ApiCalls) {
    this.#api = api;
  }

  /**
   * Rotate the webhook secret of the inbox.
   *
   * @example
   * const inbox = await vm.inbox.webhook.rotate();
   * console.log(inbox.webhook_secret !== null);
   */
  async rotate(options?: { signal?: AbortSignal }): Promise<InboxIssued> {
    return this.#api.call<InboxIssued>(
      "POST",
      `/svms/${encodeURIComponent(this.#ref())}/inbox/webhook/rotate`,
      { ...options },
    );
  }

  #ref(): string {
    return this.#api.ref();
  }
}

/**
 * The email inbox of one SVM, its Telegram bot and webhook.
 *
 * @example
 * const inbox = await vm.inbox.get();
 * console.log(inbox.address);
 */
export class SvmInbox {
  /** The Telegram bot of the inbox. */
  readonly telegram: SvmInboxTelegram;

  /** The signed webhook of the inbox. */
  readonly webhook: SvmInboxWebhook;

  readonly #api: ApiCalls;

  /**
   * @internal
   */
  constructor(api: ApiCalls) {
    this.#api = api;
    this.telegram = new SvmInboxTelegram(api);
    this.webhook = new SvmInboxWebhook(api);
  }

  /**
   * Get the inbox settings of the SVM.
   *
   * @example
   * const inbox = await vm.inbox.get();
   * console.log(inbox.enabled);
   */
  async get(options?: { signal?: AbortSignal }): Promise<Inbox> {
    return this.#api.call<Inbox>("GET", `/svms/${encodeURIComponent(this.#ref())}/inbox`, {
      ...options,
    });
  }

  /**
   * Change the inbox settings of the SVM.
   *
   * @example
   * const inbox = await vm.inbox.set({ enabled: true });
   * console.log(inbox.webhook_secret !== null);
   */
  async set(body: InboxSet, options?: { signal?: AbortSignal }): Promise<InboxIssued> {
    return this.#api.call<InboxIssued>("PUT", `/svms/${encodeURIComponent(this.#ref())}/inbox`, {
      body,
      ...options,
    });
  }

  #ref(): string {
    return this.#api.ref();
  }
}

/**
 * The messages that other SVMs send into the inbox of one SVM.
 *
 * @example
 * const sent = await vm.messages.send({ subject: "deploy", text: "v1 is live" });
 * console.log(sent.id);
 */
export class SvmMessages {
  readonly #api: ApiCalls;
  readonly #mailbox: Mailbox;

  /**
   * @internal
   */
  constructor(api: ApiCalls) {
    this.#api = api;
    this.#mailbox = new Mailbox(api);
  }

  /**
   * List one page of the messages of the SVM.
   *
   * @example
   * const page = await vm.messages.list({ all: true, limit: 10 });
   * console.log(page.messages.length);
   */
  list(options?: { all?: boolean; limit?: number; signal?: AbortSignal }): Promise<MessageList> {
    return this.#mailbox.list(options);
  }

  /**
   * Get one message of the SVM with its body.
   *
   * @example
   * const message = await vm.messages.get("01JCK3AAAAAAAAAAAAAAAAAAAA");
   * console.log(message.subject);
   */
  get(id: string, options?: { signal?: AbortSignal }): Promise<Message> {
    return this.#mailbox.get(id, options);
  }

  /**
   * Acknowledge one message of the SVM.
   *
   * @example
   * await vm.messages.ack("01JCK3AAAAAAAAAAAAAAAAAAAA");
   */
  async ack(id: string, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#mailbox.ack(id, options);
  }

  /**
   * Get the bytes of one attachment of a message.
   *
   * @example
   * const bytes = await vm.messages.attachment("01JCK3AAAAAAAAAAAAAAAAAAAA", 0);
   * console.log(bytes.length);
   */
  attachment(id: string, index: number, options?: { signal?: AbortSignal }): Promise<Uint8Array> {
    return this.#mailbox.attachment(id, index, options);
  }

  /**
   * Get the stored raw object of a message as bytes.
   *
   * @example
   * const raw = await vm.messages.raw("01JCK3AAAAAAAAAAAAAAAAAAAA");
   * console.log(new TextDecoder().decode(raw));
   */
  raw(id: string, options?: { signal?: AbortSignal }): Promise<Uint8Array> {
    return this.#mailbox.raw(id, options);
  }

  /**
   * Reply to one Telegram message of the SVM.
   *
   * @example
   * await vm.messages.reply("01JCK3AAAAAAAAAAAAAAAAAAAA", { text: "on it" });
   */
  async reply(id: string, body: MessageReply, options?: { signal?: AbortSignal }): Promise<void> {
    await this.#mailbox.reply(id, body, options);
  }

  /**
   * Send a message to the inbox of the SVM.
   *
   * @example
   * const sent = await vm.messages.send({ text: "hello" });
   * console.log(sent.id);
   */
  async send(body: MessageSend, options?: { signal?: AbortSignal }): Promise<MessageSent> {
    return this.#api.call<MessageSent>(
      "POST",
      `/svms/${encodeURIComponent(this.#ref())}/messages`,
      { body, ...options },
    );
  }

  #ref(): string {
    return this.#api.ref();
  }
}

/**
 * The email inbox of an SVM, without its webhook secret.
 *
 * @example
 * const inbox = await vm.inbox.get();
 * console.log(inbox.address);
 */
export type Inbox = components["schemas"]["Inbox"];

/**
 * The inbox of an SVM with its webhook secret, after a change or rotation.
 *
 * @example
 * const inbox = await vm.inbox.set({ enabled: true });
 * console.log(inbox.webhook_secret !== null);
 */
export type InboxIssued = components["schemas"]["InboxIssued"];

/**
 * The settings of `svms.inbox.set`.
 *
 * @example
 * await vm.inbox.set({ enabled: true, wake: false });
 */
export type InboxSet = components["schemas"]["InboxSet"];

/**
 * The settings of `svms.messages.send`.
 *
 * @example
 * await vm.messages.send({ subject: "deploy", text: "v1 is live" });
 */
export type MessageSend = components["schemas"]["MessageSend"];

/**
 * The answer of `svms.messages.send`: the id of the sent message.
 *
 * @example
 * const sent = await vm.messages.send({ text: "hello" });
 * console.log(sent.id);
 */
export type MessageSent = components["schemas"]["MessageSent"];

/**
 * The settings of `svms.inbox.telegram.set`.
 *
 * @example
 * await vm.inbox.telegram.set({ bot_token: "123456:ABC" });
 */
export type TelegramConnect = components["schemas"]["TelegramConnect"];

/**
 * The answer of `svms.inbox.telegram.set`: the bot username and a pairing code.
 *
 * @example
 * const connected = await vm.inbox.telegram.set({ bot_token: "123456:ABC" });
 * console.log(connected.pair_code);
 */
export type TelegramConnected = components["schemas"]["TelegramConnected"];

/**
 * A pairing code of the Telegram bot of an SVM and its expiry.
 *
 * @example
 * const pair = await vm.inbox.telegram.pair();
 * console.log(pair.pair_code);
 */
export type TelegramPairCode = components["schemas"]["TelegramPairCode"];

/**
 * The Telegram status of the inbox of an SVM.
 *
 * @example
 * const inbox = await vm.inbox.get();
 * console.log(inbox.telegram.connected);
 */
export type TelegramStatus = components["schemas"]["TelegramStatus"];

/**
 * The settings of `svms.inbox.telegram.users.set`.
 *
 * @example
 * await vm.inbox.telegram.users.set({ allowed_users: ["123456789"] });
 */
export type TelegramUsersSet = components["schemas"]["TelegramUsersSet"];
