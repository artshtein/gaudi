import type { Metadata } from "next"

import { Providers } from "./providers"
import "./globals.css"

export const metadata: Metadata = {
  title: "gAudI: дизайн-проект квартиры",
  description:
    "Дизайн-проект квартиры онлайн: план, анкета, концепция и готовый проект для ремонта",
}

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="ru">
      <body className="min-h-dvh antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  )
}
