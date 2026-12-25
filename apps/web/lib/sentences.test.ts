import { expect, test } from "vitest"

import { firstSentences } from "./sentences"

test("берёт первые предложения целиком", () => {
  const text = "Светлая база. Дуб 1.5 м и лён!  Третье лишнее."
  expect(firstSentences(text, 2)).toBe("Светлая база. Дуб 1.5 м и лён!")
})

test("короткий, без точки и пустой текст", () => {
  expect(firstSentences("Одно", 2)).toBe("Одно")
  expect(firstSentences("Первое. Второе без точки", 2)).toBe("Первое. Второе без точки")
  expect(firstSentences("", 2)).toBe("")
})
