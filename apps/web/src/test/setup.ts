import "@testing-library/jest-dom/vitest";

// Node >= 24 exposes an experimental localStorage global that can be undefined inside jsdom.
class MemoryStorage {
  private map = new Map<string, string>();
  get length() { return this.map.size; }
  clear() { this.map.clear(); }
  getItem(k: string) { return this.map.has(k) ? this.map.get(k)! : null; }
  setItem(k: string, v: string) { this.map.set(k, String(v)); }
  removeItem(k: string) { this.map.delete(k); }
  key(i: number) { return Array.from(this.map.keys())[i] ?? null; }
}

const ls = (() => {
  try {
    if (typeof globalThis.localStorage !== "undefined" && globalThis.localStorage && typeof globalThis.localStorage.getItem === "function") {
      return globalThis.localStorage;
    }
  } catch { /* fall through */ }
  return new MemoryStorage();
})();

Object.defineProperty(globalThis, "localStorage", { value: ls, configurable: true, writable: true });
if (typeof window !== "undefined") {
  Object.defineProperty(window, "localStorage", { value: ls, configurable: true, writable: true });
}

if (typeof Element !== "undefined" && !Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = () => undefined;
}
