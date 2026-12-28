import { afterEach, expect, test, vi } from "vitest"

import { fetchWithReadTimeout, READ_TIMEOUT_MS } from "./http"

/** Сеть, которая молчит: ответа нет, пока запрос не оборвут. */
function silentNetwork() {
  const seen: (AbortSignal | undefined)[] = []
  vi.stubGlobal("fetch", (_: Request, init?: RequestInit) => {
    seen.push(init?.signal ?? undefined)
    return new Promise((_, reject) =>
      init?.signal?.addEventListener("abort", () => reject(init.signal!.reason)),
    )
  })
  return seen
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

test("чтение без ответа обрывается через READ_TIMEOUT_MS", async () => {
  silentNetwork()
  vi.useFakeTimers()
  const got = expect(fetchWithReadTimeout(new Request("http://x/api"))).rejects.toThrow("timeout")
  await vi.advanceTimersByTimeAsync(READ_TIMEOUT_MS)
  await got
})

test("отмена от react-query по-прежнему работает", async () => {
  silentNetwork()
  const mine = new AbortController()
  const got = fetchWithReadTimeout(new Request("http://x/api", { signal: mine.signal }))
  mine.abort(new Error("ушли со страницы"))
  await expect(got).rejects.toThrow()
})

test("запись не обрываем: повторять её вслепую нельзя", () => {
  const seen = silentNetwork()
  void fetchWithReadTimeout(new Request("http://x/api", { method: "POST" }))
  expect(seen).toEqual([undefined])
})
