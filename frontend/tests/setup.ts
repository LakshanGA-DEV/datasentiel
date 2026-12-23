import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// Layout APIs that jsdom does not have.
class Observer {
  constructor(private readonly callback: (entries: unknown[]) => void = () => {}) {}
  observe(target: Element) {
    const size = [{ inlineSize: 600, blockSize: 240 }];
    this.callback([{ target, contentRect: { width: 600, height: 240 }, contentBoxSize: size, borderBoxSize: size }]);
  }
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver = Observer as never;
window.matchMedia = ((query: string) => ({ matches: query.includes("reduce"), media: query, addEventListener() {}, removeEventListener() {} })) as never;
for (const [name, value] of [["offsetWidth", 600], ["offsetHeight", 240], ["clientWidth", 600], ["clientHeight", 240]] as const) {
  Object.defineProperty(HTMLElement.prototype, name, { configurable: true, value });
}
Element.prototype.scrollIntoView = () => {};
Element.prototype.hasPointerCapture = () => false;
HTMLElement.prototype.getBoundingClientRect = () => ({ width: 600, height: 240, top: 0, left: 0, right: 600, bottom: 240, x: 0, y: 0, toJSON() {} }) as DOMRect;
