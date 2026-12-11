import { describe, expect, it } from "vitest"

import { plural } from "./plural"

describe("plural", () => {
  it.each([
    [1, "лист"],
    [2, "листа"],
    [5, "листов"],
    [11, "листов"],
    [21, "лист"],
    [22, "листа"],
    [30, "листов"],
    [31, "лист"],
    [112, "листов"],
  ])("%i", (n, w) => expect(plural(n, "лист", "листа", "листов")).toBe(w))
})
