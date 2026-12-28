/**
 * Первые n предложений текста. Без просмотра назад в регулярном выражении: Safari до 16.4
 * его не разбирает, и страница не открывается целиком.
 */
export function firstSentences(text: string, n: number): string {
  const parts = text.trim().match(/[^]+?[.!?]+(?=\s|$)|[^]+$/g) ?? []
  return parts
    .slice(0, n)
    .map((p) => p.trim())
    .join(" ")
}
