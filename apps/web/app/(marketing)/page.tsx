"use client"

import { usePathname } from "next/navigation"

import "../gaudi-fonts.css"
import { AuthTransition } from "./auth-transition"
import { Walkthrough } from "./walkthrough"

export default function LandingPage() {
  const path = usePathname()
  const mode = path === "/auth/login" ? "login" : path === "/auth/register" ? "register" : null
  return (
    <>
      <Walkthrough authMode={mode} />
      <AuthTransition mode={mode} />
    </>
  )
}
