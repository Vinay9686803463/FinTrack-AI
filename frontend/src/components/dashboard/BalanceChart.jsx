import { Curve } from 'recharts'

export default function BalanceChart({ profile, labels }) {
  // Normalized illustration coordinates, not balances or transaction history.
  const points = profile.map((y, i) => ({ x: 6 + (i * 440) / (profile.length - 1), y }))
  const end = points.at(-1)

  return (
    <div className="balance-chart" aria-hidden="true">
      <svg viewBox="0 0 452 136" fill="none" className="w-full overflow-visible">
        <defs>
          <linearGradient id="balance-ink">
            <stop stopColor="#3695ff" />
            <stop offset=".44" stopColor="#587bff" />
            <stop offset="1" stopColor="#a371ff" />
          </linearGradient>
          <linearGradient id="area-fade" x2="0" y2="1">
            <stop stopColor="white" stopOpacity=".38" />
            <stop offset="1" stopColor="white" stopOpacity="0" />
          </linearGradient>
          <mask id="area-mask">
            <rect width="452" height="136" fill="url(#area-fade)" />
          </mask>
        </defs>
        {[18, 54, 90, 126].map((y) => (
          <path key={y} d={`M6 ${y}h440`} stroke="#a0b6ed" strokeOpacity=".16" strokeDasharray="4 5" />
        ))}
        <g mask="url(#area-mask)">
          <Curve layout="horizontal" type="monotone" points={points} baseLine={136} fill="url(#balance-ink)" />
        </g>
        <Curve layout="horizontal" type="monotone" points={points} stroke="url(#balance-ink)" strokeWidth={3.5} strokeLinecap="round" />
        <path d={`M446 ${end.y}V126`} stroke="#a371ff" strokeOpacity=".6" strokeDasharray="3 4" />
        <circle cx="446" cy={end.y} r="13" fill="#a371ff" opacity=".2" />
        <circle cx="446" cy={end.y} r="6" fill="#9162ff" stroke="white" strokeWidth="2.5" />
      </svg>
      <div className="flex justify-between text-muted">
        {labels.map((label) => <span key={label}>{label}</span>)}
      </div>
    </div>
  )
}
