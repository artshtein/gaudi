import { SiteHeader } from "@/components/site-header"

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <SiteHeader />
      <main className="mx-auto flex max-w-md flex-col px-4 py-12">{children}</main>
    </>
  )
}
