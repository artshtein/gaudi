/** Отдельно от convert.ts: проверка не тянет three в бандл страницы. */
export function hasWebGL(): boolean {
  try {
    const c = document.createElement("canvas")
    return Boolean(c.getContext("webgl2") ?? c.getContext("webgl"))
  } catch {
    return false
  }
}
