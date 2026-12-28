import path from "node:path"

import { defineConfig } from "vitest/config"

export default defineConfig({
  resolve: { alias: { "@": path.resolve(__dirname) } },
  test: {
    include: ["features/**/*.test.ts", "lib/**/*.test.ts", "components/**/*.test.ts"],
    environment: "node",
  },
})
