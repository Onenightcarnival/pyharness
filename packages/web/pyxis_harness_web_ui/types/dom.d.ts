// The page's scripts reach elements by selector and by event target, and keep values of their own on them:
// a property the DOM's types do not name reads as `any` there, and nowhere else.
interface EventTarget {
  [name: string]: any;
}
interface Event {
  [name: string]: any;
}
interface ParentNode {
  querySelector(selectors: string): any;
  querySelectorAll(selectors: string): NodeListOf<any>;
}
interface Element {
  closest(selectors: string): any;
}
interface Error {
  status?: number;
}
/** A host with several workbenches (the desktop app): each a harness with a page of its own. */
interface Window {
  pyhDesktop?: {
    workbenches(): Promise<{ id: string; title?: string; current: boolean }[]>;
    open(id: string): Promise<boolean>;
  };
}
