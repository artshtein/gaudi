import { expect, it } from "vitest"

import { mergeTags, photoUrl } from "./photos"

it("список картинок от сервера, пометки из браузера", () => {
  const server = [
    { key: "refs/p/a.jpg", tags: [] },
    { key: "refs/p/b.jpg", tags: ["light"] },
  ]
  const local = [
    { key: "refs/p/a.jpg", tags: ["color"] },
    { key: "refs/p/gone.jpg", tags: ["mood"] },
  ]
  expect(mergeTags(server, local)).toEqual([
    { key: "refs/p/a.jpg", tags: ["color"] },
    { key: "refs/p/b.jpg", tags: ["light"] },
  ])
})

it("адрес картинки строится по проекту и вопросу", () => {
  expect(photoUrl("p", "q", { key: "refs/p/a.jpg", tags: [] })).toBe(
    "/api/v1/projects/p/brief/photos/q/a.jpg",
  )
})
