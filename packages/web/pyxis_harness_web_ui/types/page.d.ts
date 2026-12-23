// The page's interface for plugins, version 1 (`PAGE_API`).
//
// | a plugin's page module reaches        | through                                     |
// |---------------------------------------|---------------------------------------------|
// | `ctx`                                 | `apply(ctx)` of what its factory returns    |
// | helpers                               | `require("pyxis-harness")`                  |
// | state, events, actions, slots, seats  | `import("pyxis-harness/<module>.js")`       |

declare module "pyxis-harness" {
  export type Dispose = () => void;
  export type Mount<Props = Record<string, never>> = (el: HTMLElement, props: Props) => void | Dispose;

  export interface SessionRecord {
    id: string;
    title?: string;
    model?: string | null;
    workspace?: string | null;
    mode?: string | null;
    preset?: string | null;
    temporary?: boolean;
    busy?: boolean;
    updated_at?: number | string;
    context_window?: number | null;
    messages?: unknown[];
    changes?: { run_id: string; seq?: number; [field: string]: unknown }[];
    turns?: Record<string, unknown>[];
    [field: string]: unknown;
  }
  export interface Health {
    ok: boolean;
    profile?: string;
    generation: number;
    model?: string;
    restart_pending?: boolean;
    supervised?: boolean;
    workspace?: { path: string; [field: string]: unknown };
    features?: { models?: boolean; workspaces?: boolean; temporary?: boolean };
    [field: string]: unknown;
  }
  export interface ModelDirectory {
    default?: string | null;
    groups: { title: string; models: { spec: string; id?: string; name?: string; [field: string]: unknown }[] }[];
    [field: string]: unknown;
  }
  export interface AgentOptions {
    presets: { id: string; title?: string; [field: string]: unknown }[];
    modes: { id: string; title?: string; [field: string]: unknown }[];
    default_preset: string;
    default_mode: string;
    /** The engines of a session service that carries several: each names its own permission modes. */
    engines?: {
      id: string;
      title: string;
      kind?: string;
      connected?: boolean;
      default?: boolean;
      modes?: { id: string; title?: string; [field: string]: unknown }[];
    }[];
    default_engine?: string | null;
    [field: string]: unknown;
  }
  export interface PluginEntries {
    entries: { id: string; name?: string; state: string; provides?: string; [field: string]: unknown }[];
    bundles: { bundle: string; enabled?: boolean; [field: string]: unknown }[];
    [field: string]: unknown;
  }

  /** What the page knows; a plugin reads it and follows the events. */
  export interface PageState {
    sessions: SessionRecord[];
    workspaces: { recent?: { root: string; name: string }[]; picker?: string; [field: string]: unknown } | null;
    current: string | null;
    session: SessionRecord | null;
    view: "chat" | "panel";
    panel: string | null;
    phase?: "hero" | "active";
    health: Health | null;
    streaming: boolean;
    directory: ModelDirectory | null;
    agent: AgentOptions | null;
    entries: PluginEntries | null;
  }

  export type RunEvent =
    | { type: "token" | "reasoning"; text: string }
    | { type: "image"; url: string }
    | { type: "tool_call"; id: string; name: string; args: Record<string, unknown> }
    | { type: "tool_review"; id: string; [field: string]: unknown }
    | { type: "tool_result"; id: string; name: string; [field: string]: unknown }
    | { type: "context"; system: number; tools: number; messages: number }
    | { type: "compact"; summary?: string; [field: string]: unknown }
    | { type: "references"; refs: unknown[] }
    | { type: "interrupt"; interrupts: unknown[]; deadline?: number | null }
    | { type: "retry"; attempt: number; max_retries: number; code: string; delay_ms: number }
    | { type: "error"; code: string; message: string; continuable?: boolean }
    | { type: "done"; outcome: string; restart_pending?: boolean; extras?: Record<string, unknown> };

  /** Event name -> what its listeners receive. */
  export interface PageEvents {
    health: Health;
    offline: undefined;
    sessions: undefined;
    session: SessionRecord | null;
    view: undefined;
    phase: undefined;
    title: undefined;
    layout: undefined;
    draft: undefined;
    directory: undefined;
    agent: undefined;
    entries: PluginEntries;
    pins: undefined;
    prefs: undefined;
    dismiss: undefined;
    ready: undefined;
    run: RunEvent;
    reveal: { path: string; element: string };
    restart: { phase: "waiting" | "done" | "failed"; generation?: number };
  }

  export interface TabOptions {
    params?: Record<string, unknown>;
    replaceTab?: string;
  }
  /** Action name -> the function the region that provides it implements. */
  export interface PageActions {
    showSidebar(): void;
    hideSidebar(): void;
    collapseSidebar(): void;
    dockRightbar(dock: { shown: boolean; width: number; resizing?: boolean }): void;
    openSettings(tab?: string): void | Promise<void>;
    openTab(kind: string, options?: TabOptions): string | null;
    openFile(path: string, params?: Record<string, unknown>): string | null;
    closeTab(id: string): void;
    revealSpot(path: string, element: string): void;
    hasFile(path: string): boolean;
    rightbarOpen(): boolean;
    toggleRightbar(): void;
    addSelection(spot: { path: string; element?: string; lines?: [number, number] | null; excerpt: string; text?: string }): void;
    noteHandEdit(path: string, change: { old: string; new: string } | null): void;
    /** Send `text` as the user's next message of the current session; rejects when the harness did not take it. */
    sendMessage(text: string): Promise<void>;
    /** Cancel the running turn of the current session. */
    cancelRun(): Promise<void>;
  }

  export interface RightbarTab {
    id: string;
    kind: string;
    params: Record<string, any>;
    title: string;
    store: Record<string, any>;
    setTitle(title: string): void;
    close(): void;
    openTab(kind: string, options?: TabOptions): string | null;
    openFile(path: string, params?: Record<string, unknown>): string | null;
    replaceWith(kind: string, options?: TabOptions): string | null;
  }
  export interface FileProps {
    path: string;
    root: string;
    name: string;
    session: SessionRecord | null;
  }
  export interface RendererProps extends FileProps {
    raw: string;
    takeReveal(): string | null;
    point(spot: { element?: string; lines?: [number, number] | null; excerpt: string; text?: string }): void;
    edited(change?: { old: string; new: string }): void;
    setTools(tools: { icon: string; title: string; pressed?: boolean; run(): void }[]): void;
  }

  type Named = { id: string; key?: string } | { key: string; id?: string };
  type Ordered = { order?: number };
  /** Slot name -> what an entry states, and what its `mount` receives. */
  export interface Slots {
    "sidebar.panellist": { spec: Named & Ordered & { label: string; icon?: string; description?: string }; props: Record<string, never> };
    "sidebar.more": { spec: Named & Ordered & { label: string; icon?: string; onPick?(): void }; props: Record<string, never> };
    topbar: { spec: Named & Ordered & { place?: "lead" | "title" | "trail" | "below" }; props: Record<string, never> };
    main: { spec: Named & { label?: string }; props: { session: SessionRecord | null } };
    "conversation.composer.dock": { spec: Named & Ordered; props: { session: SessionRecord | null } };
    "settings.sections": { spec: Named & Ordered & { label: string; icon?: string }; props: Record<string, never> };
    "settings.general": { spec: Named & Ordered; props: Record<string, never> };
    "rightbar.tabs": {
      spec: Named & Ordered & {
        label: string;
        icon?: string;
        iconClass?: string;
        guide?: { title?: string; description?: string; order?: number };
        multiple?: boolean;
        contentId?(params: Record<string, any>): string;
        title?(params: Record<string, any>): string;
      };
      props: { session: SessionRecord | null; workspace: string; tab: RightbarTab };
    };
    "file.renderers": { spec: Named & Ordered & { label: string; match(name: string): boolean }; props: RendererProps };
    "file.exports": {
      spec: Named & Ordered & { label: string; match?(name: string): boolean; run(props: FileProps): void | Promise<void> };
      props: FileProps;
    };
  }
  export type SlotName = keyof Slots;
  export type SlotMount<K extends SlotName> = K extends "file.renderers"
    ? (el: HTMLElement, props: RendererProps) => void | Dispose | { dispose(): void; reload?(): void }
    : Mount<Slots[K]["props"]>;
  export type SlotSpec<K extends SlotName> = { slot: K; mount?: SlotMount<K> } & Slots[K]["spec"];
  export type SlotEntry<K extends SlotName = SlotName> = SlotSpec<K> & { key: string; owner: string; order: number };

  export type SeatName = "frame" | "sidebar" | "conversation" | "rightbar" | "settings";
  export interface Command {
    name: string;
    description?: string;
    icon?: string;
    order?: number;
    when?(): boolean;
    run(args: string): void | Promise<void>;
  }

  /** What `apply(ctx)` receives; everything registered through it is undone with the plugin. */
  export interface PluginContext {
    entry: string;
    pageApi: number;
    locale: "zh" | "en";
    theme(): string;
    slots: {
      register<K extends SlotName>(spec: SlotSpec<K>, mount?: SlotMount<K>): Dispose;
      list<K extends SlotName>(name: K): SlotEntry<K>[];
    };
    seats: { register(spec: { seat: SeatName; label?: string }, mount: (el: HTMLElement) => void): Dispose };
    commands: {
      register(command: Command): Dispose;
      list(): { name: string; description?: string; owner: string }[];
    };
    api(path: string, init?: RequestInit): Promise<any>;
    host: { call(method: string, args?: Record<string, unknown>): Promise<any> };
    /** An ES module the plugin registered beside its script (`register_client(..., modules=[name])`). */
    module(name: string): Promise<any>;
    rightbar: {
      openTab(kind: string, options?: TabOptions): string | null;
      openFile(path: string, params?: Record<string, unknown>): string | null;
      close(tabId: string): void;
      isExpanded(): boolean;
      toggle(): void;
      hasFile(path: string): boolean;
    };
    on<K extends keyof PageEvents>(name: K, listener: (data: PageEvents[K]) => void): Dispose;
    effect(cleanup: Dispose): Dispose;
    session(): SessionRecord | null;
    dispose(): void;
  }
  /** What a plugin's file hands `window.__PyhModules__.load`. */
  export interface PageModule {
    id: string;
    pageApi?: number;
    factory(require: (name: "pyxis-harness") => typeof import("pyxis-harness")): { apply?(ctx: PluginContext): void | Promise<void> } | void;
  }

  export function h(tag: string, attrs?: Record<string, any> | null, ...children: any[]): HTMLElement;
  export function icon(name: string, cls?: string): string;
  export function esc(value: unknown): string;
  export function toast(text: string): void;
  export function api(path: string, init?: RequestInit): Promise<Response>;
  export function json(path: string, init?: RequestInit): Promise<any>;
  export function markdown(source: string): string;
  export function copyText(text: string, button?: Element): Promise<void>;
  export function writeClipboard(text: string): Promise<void>;
  export function confirmDialog(text: string, label?: string, title?: string): Promise<boolean>;
  export function confirmRestart(): Promise<boolean>;
  export function promptDialog(title: string, value?: string, confirmLabel?: string): Promise<string | null>;
  export function waitForRestart(): Promise<Health | null>;
  export function openPanel(key: string): void;
  export function modelSelect(attr: string, current: string | null | undefined, emptyLabel: string): string;
  export function parseAmount(text: string): number | null;
  export function fmtAmount(amount: number | null | undefined): string;
  export function amountAttrs(): string;
  export const T: Record<string, any>;
  export const locale: "zh" | "en";
}

declare module "pyxis-harness/state.js" {
  export const state: import("pyxis-harness").PageState;
}
declare module "pyxis-harness/events.js" {
  import type { Dispose, PageEvents } from "pyxis-harness";
  export function on<K extends keyof PageEvents>(name: K, listener: (data: PageEvents[K]) => void): Dispose;
  export function emit<K extends keyof PageEvents>(name: K, data?: PageEvents[K]): void;
}
declare module "pyxis-harness/actions.js" {
  import type { PageActions } from "pyxis-harness";
  export function act<K extends keyof PageActions>(name: K, ...args: Parameters<PageActions[K]>): ReturnType<PageActions[K]>;
  export function provide(actions: Partial<PageActions>): void;
}
declare module "pyxis-harness/session.js" {
  import type { SessionRecord } from "pyxis-harness";
  export function newSession(): void;
  export function openSession(id: string): Promise<void>;
  export function enterSession(session: SessionRecord): void;
  export function openPanel(key: string): void;
  export function refreshSessions(): Promise<void>;
}
declare module "pyxis-harness/slots.js" {
  import type { Dispose, SlotEntry, SlotName, Slots } from "pyxis-harness";
  export function slotList<K extends SlotName>(name: K): SlotEntry<K>[];
  export function slotGet<K extends SlotName>(name: K, key: string): SlotEntry<K> | null;
  export function onSlot(name: SlotName, listener: () => void): Dispose;
  export function mountEntry<K extends SlotName>(entry: SlotEntry<K>, container: HTMLElement, props: Slots[K]["props"]): Dispose;
  export function showSlot<K extends SlotName>(name: K, spot: (entry: SlotEntry<K>) => Element, props: Slots[K]["props"]): Dispose;
}
declare module "pyxis-harness/seats.js" {
  import type { SeatName } from "pyxis-harness";
  export function seatAt(name: SeatName, el: HTMLElement): void;
}

interface Window {
  __PyhModules__: { load(module: import("pyxis-harness").PageModule): void };
}
