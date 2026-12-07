import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const layout = await readFile(new URL("../app/layout.tsx", import.meta.url), "utf8");
const styles = await readFile(new URL("../app/globals.css", import.meta.url), "utf8");

test("root layout has no build-time Google Font dependency", () => {
  assert.doesNotMatch(layout, /next\/font\/google/);
  assert.doesNotMatch(layout, /googleapis\.com/);
});

test("font theme tokens resolve to concrete fallback stacks", () => {
  assert.doesNotMatch(styles, /--font-(?:sans|mono):\s*var\(--font-(?:sans|mono)\)/);
  assert.match(styles, /--font-sans:\s*"Playfair Display",\s*ui-serif/);
  assert.match(styles, /--font-mono:\s*"JetBrains Mono",\s*ui-monospace/);
});
