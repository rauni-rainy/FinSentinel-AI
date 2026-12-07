import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests/browser",
  use: { baseURL: "http://127.0.0.1:3141", channel: process.env.PW_CHANNEL || undefined },
  webServer: {
    command: "node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3141",
    url: "http://127.0.0.1:3141/data-ops",
  },
});
