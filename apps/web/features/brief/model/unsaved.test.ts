import { beforeEach, describe, expect, it, vi } from "vitest"

import { overlay, readUnsaved, writeUnsaved } from "./unsaved"

describe("несохранённые ответы", () => {
  beforeEach(() => {
    const data = new Map<string, string>()
    vi.stubGlobal("localStorage", {
      getItem: (k: string) => data.get(k) ?? null,
      setItem: (k: string, v: string) => void data.set(k, v),
      removeItem: (k: string) => void data.delete(k),
    })
  })

  it("хранятся отдельно по проектам и исчезают после сохранения", () => {
    writeUnsaved("a", { q: "да" })
    expect(readUnsaved("a")).toEqual({ q: "да" })
    expect(readUnsaved("b")).toEqual({})
    writeUnsaved("a", {})
    expect(localStorage.getItem("gaudi:brief:a")).toBeNull()
  })

  it("старше недели и битые не берём", () => {
    writeUnsaved("a", { q: "да" }, 1000)
    expect(readUnsaved("a", 1000 + 8 * 24 * 3600 * 1000)).toEqual({})
    localStorage.setItem("gaudi:brief:a", "{")
    expect(readUnsaved("a")).toEqual({})
  })

  it("закрытое хранилище не роняет анкету", () => {
    vi.stubGlobal("localStorage", {
      getItem: () => {
        throw new Error("SecurityError")
      },
      setItem: () => {
        throw new Error("QuotaExceededError")
      },
    })
    expect(() => writeUnsaved("a", { q: 1 })).not.toThrow()
    expect(readUnsaved("a")).toEqual({})
  })

  it("стёртый ответ остаётся стёртым", () => {
    expect(overlay({ a: 1, b: 2 }, { a: null, c: 3 })).toEqual({ b: 2, c: 3 })
  })
})
