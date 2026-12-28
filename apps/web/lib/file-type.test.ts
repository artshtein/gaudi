import { expect, it } from "vitest"

import { fileType } from "./file-type"

it.each([
  ["IMG_1.HEIC", "", "image/heic"],
  ["IMG_1.heif", "application/octet-stream", "image/heic"],
  ["IMG_1.heic", "image/heif", "image/heic"],
  ["план.JPG", "", "image/jpeg"],
  ["план.pdf", "", "application/pdf"],
  ["план.pdf", "image/png", "image/png"],
  ["заметки.txt", "text/plain", "text/plain"],
  ["файл", "", "application/octet-stream"],
])("%s с типом «%s»: %s", (name, type, expected) => {
  expect(fileType({ name, type })).toBe(expected)
})
