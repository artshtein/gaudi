// Знакомство показываем один раз, сразу после регистрации (SPEC 5.1). Отметка живёт в этой
// вкладке и привязана к пользователю: поле в базе не нужно, вход в аккаунт её не ставит.
const KEY = "gaudi:welcome"

/** Куда вести после регистрации. Хранилище закрыто настройками браузера: сразу к проекту. */
export function afterRegisterHref(userId: string): string {
  try {
    sessionStorage.setItem(KEY, userId)
    return "/app/welcome"
  } catch {
    return "/app/new"
  }
}

export function welcomePending(userId: string | undefined): boolean {
  try {
    return !!userId && sessionStorage.getItem(KEY) === userId
  } catch {
    return false
  }
}

export function finishWelcome() {
  try {
    sessionStorage.removeItem(KEY)
  } catch {
    // читать отметку тоже не получится, экран не откроется
  }
}
