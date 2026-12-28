import { expect, test } from "vitest"

import { ordersPollMs } from "./hooks"

test("пока проект готовится, список заказов обновляется часто", () => {
  expect(ordersPollMs([{ status: "delivered" }, { status: "generating" }])).toBe(5_000)
  expect(ordersPollMs([{ status: "queued" }])).toBe(5_000)
})

test("без работы список обновляется редко, чтобы увидеть новые заказы", () => {
  expect(ordersPollMs([{ status: "review" }])).toBe(30_000)
  expect(ordersPollMs(undefined)).toBe(30_000)
})
