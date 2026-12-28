const pen = {
  viewBox: "0 0 48 48",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.25,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
} as const

export function Apartment() {
  return (
    <svg {...pen}>
      <path d="M8 43V5h22l10 10v28ZM30 5v10h10M15 14h8m-8 7h18v15H15ZM22 21v6m0 5v4m0-7h4m4 0h3" />
    </svg>
  )
}

export function Building() {
  return (
    <svg {...pen}>
      <path d="M2 42h44M6 42V17l15-5v30m0-30V5h15v37M36 21l6 2v19M11 22v2m5-4v2m-5 7v2m5-4v2m10-18v2m5-2v2m-5 5v2m5-2v2m-5 5v2m5-2v2m-5 15v-8h5v8M11 42v-6h5v6" />
    </svg>
  )
}

export function Measure() {
  return (
    <svg {...pen}>
      <path d="M5 33 33 5l10 10-28 28ZM10 28l4 4m1-9 2 2m3-7 4 4m1-9 2 2m3-7 4 4M4 13V4h9m22 40h9v-9" />
    </svg>
  )
}
