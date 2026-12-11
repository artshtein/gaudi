"use client"

import { Suspense, use } from "react"

import { ErrorState, LoadingState } from "@/components/screen-states"
import { BriefScreen } from "@/features/brief/components/brief-screen"
import { useBriefConfig, useBriefState } from "@/features/brief/model/hooks"
import { errorMessage } from "@/lib/http"

function Brief({ id }: { id: string }) {
  const cfg = useBriefConfig()
  const state = useBriefState(id)
  if (cfg.isPending || state.isPending) return <LoadingState />
  if (cfg.isError || state.isError)
    return (
      <ErrorState
        message={errorMessage(cfg.error ?? state.error)}
        onRetry={() => {
          void cfg.refetch()
          void state.refetch()
        }}
      />
    )
  return (
    <BriefScreen
      projectId={id}
      cfg={cfg.data}
      initial={state.data.answers}
      plan={state.data.plan}
    />
  )
}

export default function BriefPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  return (
    <Suspense fallback={<LoadingState />}>
      <Brief id={id} />
    </Suspense>
  )
}
