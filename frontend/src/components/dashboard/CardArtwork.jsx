import { Nfc } from 'lucide-react'

// Guilloché lines follow the cut of the card, like engraving on a banknote.
export default function CardArtwork() {
  return (
    <svg className="card-art" viewBox="0 0 288 180" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="card-ink" x1="0" y1="16" x2="288" y2="164" gradientUnits="userSpaceOnUse">
          <stop stopColor="#3379fc" />
          <stop offset=".38" stopColor="#5459ee" />
          <stop offset=".8" stopColor="#8962f9" />
          <stop offset="1" stopColor="#5736c8" />
        </linearGradient>
        <linearGradient id="chip" x1="24" y1="22" x2="66" y2="52" gradientUnits="userSpaceOnUse">
          <stop stopColor="#c7c8e6" />
          <stop offset=".46" stopColor="#fcfcff" />
          <stop offset="1" stopColor="#9c9ebc" />
        </linearGradient>
        <clipPath id="card-cut">
          <rect width="288" height="180" rx="20" />
        </clipPath>
      </defs>
      <g clipPath="url(#card-cut)">
        <rect width="288" height="180" fill="url(#card-ink)" />
        <g stroke="#dfdeff" strokeWidth=".75" opacity=".36">
          {Array.from({ length: 37 }, (_, i) => (
            <path key={i} d={`M${55 + i * 6} -30 C${168 + i * 3} 42 ${54 + i * 5} ${40 + i * 4} 318 ${60 + i * 3}`} />
          ))}
        </g>
        <g stroke="#f8f8ff" strokeWidth=".7" opacity=".24">
          {Array.from({ length: 22 }, (_, i) => (
            <path key={i} d={`M20 ${185 + i * 4} C136 ${42 - i} 245 ${210 - i * 8} 318 ${18 + i * 2}`} />
          ))}
        </g>
        <rect x="1" y="1" width="286" height="178" stroke="white" strokeOpacity=".24" rx="19" />
      </g>
      <rect x="24" y="22" width="40" height="30" rx="6" fill="url(#chip)" />
      <path
        d="M24 32h12l5-5v-5m-5 10v10l5 5v5m-17-10h12m5-15h8l4 5h11m-11 0v10l-4 5h-8m12-5h11"
        stroke="#75799b"
        strokeWidth="1"
      />
      <Nfc x="236" y="19" width="28" height="28" color="#fff" strokeWidth="1.7" />
      <circle cx="228" cy="144" r="16" fill="#fff" opacity=".8" />
      <circle cx="248" cy="144" r="16" fill="#fff" opacity=".48" />
    </svg>
  )
}
