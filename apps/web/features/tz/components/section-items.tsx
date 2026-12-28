import styles from "./tz.module.css"

const AUTO = " (решит дизайнер)"

/** Сначала то, что клиент выбрал сам. Пропущенные вопросы свёрнуты: их решаем за него. */
export function SectionItems({ items }: { items: string[] }) {
  const own = items.filter((i) => !i.endsWith(AUTO))
  const auto = items.filter((i) => i.endsWith(AUTO)).map((i) => i.slice(0, -AUTO.length))
  return (
    <>
      {own.length > 0 && (
        <ul className={styles.details}>
          {own.map((i) => (
            <li key={i}>{i}</li>
          ))}
        </ul>
      )}
      {auto.length > 0 && (
        <details className={styles.auto}>
          <summary>Решим за вас: {auto.length}</summary>
          <ul className={styles.details}>
            {auto.map((i) => (
              <li key={i}>{i}</li>
            ))}
          </ul>
        </details>
      )}
    </>
  )
}
