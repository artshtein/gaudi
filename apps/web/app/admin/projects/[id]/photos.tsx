import type { Schemas } from "@/lib/http"

import s from "./photos.module.css"

/** Картинки клиента рядом с ответом анкеты: оригинал по клику, под ним пометки. */
export function Photos({ items }: { items: Schemas["AdminPhotoOut"][] }) {
  return (
    <ul className={s.photos} aria-label="Картинки клиента">
      {items.map((p, i) => (
        <li key={p.url}>
          <a href={p.url} target="_blank" rel="noreferrer">
            {/* eslint-disable-next-line @next/next/no-img-element -- presigned URL */}
            <img src={p.url} alt={`Картинка клиента ${i + 1}`} loading="lazy" />
          </a>
          <span>{p.tags.join(", ") || "без пометок"}</span>
        </li>
      ))}
    </ul>
  )
}
