import { expect, test } from "@playwright/test"

import { signUpWithProject } from "./helpers"

test("вошедший клиент на странице входа сразу попадает к проектам", async ({ page }) => {
  const { projectId } = await signUpWithProject(page)
  await page.goto("/auth/login")
  await expect(page).toHaveURL(/\/app$/)
  await page.goto("/auth/register")
  await expect(page).toHaveURL(/\/app$/)
  await page.goto(`/auth/login?next=/app/p/${projectId}/plan`, { waitUntil: "commit" })
  await expect(page).toHaveURL(new RegExp(`/app/p/${projectId}/plan$`))
  // чужой адрес в next не открываем
  await page.goto("/auth/login?next=https://example.com", { waitUntil: "commit" })
  await expect(page).toHaveURL(/\/app$/)
})
