import s from "./line.module.css"

function Walls() {
  return (
    <g strokeWidth="10">
      <path pathLength="1" d="M98 44H50V368H342" />
      <path pathLength="1" d="M414 368H538V260" />
      <path pathLength="1" d="M538 132V44H474" />
      <path pathLength="1" d="M338 44H214" />
      <g strokeWidth="6">
        <path pathLength="1" d="M266 44V228H250" />
        <path pathLength="1" d="M50 228H186" />
        <path pathLength="1" d="M202 228V298M202 362V368" />
        <path pathLength="1" d="M330 240H410M450 240H538" />
      </g>
    </g>
  )
}

export function PlanDrawing({ waiting }: { waiting: boolean }) {
  return (
    <svg
      className={s.plan}
      data-waiting={waiting}
      viewBox="0 0 588 410"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
    >
      {waiting && (
        <g className={s.guide}>
          <Walls />
        </g>
      )}
      <g className={s.ink}>
        <g className={s.dimensions} opacity=".68" strokeWidth="1.2">
          <path pathLength="1" d="M40 14H548M50 5V34M266 5V34M538 5V34" />
          <path
            pathLength="1"
            d="M548 396H40M50 380V405M202 380V405M342 380V405M414 380V405M538 380V405"
          />
          <path pathLength="1" d="M17 34V378M8 44H40M8 228H40M8 368H40" />
          <path pathLength="1" d="M571 378V34M548 44H580M548 132H580M548 260H580M548 368H580" />
          <path
            pathLength="1"
            strokeWidth="2"
            d="M44 20l12-12M260 20l12-12M532 20l12-12M44 402l12-12M196 402l12-12M336 402l12-12M408 402l12-12M532 402l12-12M11 50l12-12M11 234l12-12M11 374l12-12M565 50l12-12M565 138l12-12M565 266l12-12M565 374l12-12"
          />
        </g>

        <g className={s.walls}>
          <Walls />
        </g>

        <g className={s.openings}>
          <path pathLength="1" d="M98 49V39H214V49ZM98 44H214M154 39V49M158 39V49" />
          <path pathLength="1" d="M338 49V39H474V49ZM338 44H474M404 39V49M408 39V49" />
          <path pathLength="1" d="M533 132H543V260H533ZM538 132V260M533 194H543M533 198H543" />
          <path pathLength="1" strokeWidth="3" d="M186 228V164M202 298H138M342 368V296" />
          <path
            pathLength="1"
            d="M186 164a64 64 0 0 1 64 64M138 298a64 64 0 0 0 64 64M342 296a72 72 0 0 1 72 72"
          />
        </g>

        <g className={s.rooms} opacity=".8" strokeLinejoin="round">
          <g>
            <rect x="58" y="84" width="116" height="104" rx="3" />
            <rect x="63" y="90" width="21" height="42" rx="5" />
            <rect x="63" y="140" width="21" height="42" rx="5" />
            <path d="M90 84V188M98 84V164L122 188M98 164H122V188M58 54H80V76H58ZM58 196H80V218H58Z" />
            <path d="M232 50H260V145H232ZM232 50L260 97H232L260 145" />
          </g>
          <g>
            <rect x="310" y="85" width="58" height="114" rx="5" />
            <path d="M310 94H368M310 190H368M322 94V190M322 126H368M322 158H368" />
            <circle cx="430" cy="142" r="28" />
            <path d="M416 141l13-10 10 13-13 10z" />
            <g transform="rotate(32 491 91)">
              <rect x="467" y="68" width="48" height="46" rx="8" />
              <path d="M473 114V76H509V114M467 76H515" />
            </g>
          </g>
          <g>
            <path d="M58 235H108V358H58ZM156 235V264H196V235Z" />
            <rect x="63" y="240" width="40" height="113" rx="18" />
            <rect x="160" y="241" width="32" height="19" rx="5" />
            <path d="M176 237V246M119 235H149V261a15 15 0 0 1-30 0ZM119 245H149" />
            <circle cx="83" cy="252" r="2" />
          </g>
          <g>
            <path d="M458 360V308H530V360ZM458 308L494 360V308L530 360M210 360V328H303V360ZM241 328V360M272 328V360" />
          </g>
        </g>
      </g>
    </svg>
  )
}
