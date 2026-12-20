import { ChartNoAxesColumn, Target, Wallet } from 'lucide-react'
import { NavLink } from 'react-router-dom'
import Brand from '../common/Brand'
import GoogleLoginButton from './GoogleLoginButton'
import '../../styles/auth.css'

function GrowthChart() {
  const line = 'M-2 216 C46 215 49 175 94 178 S158 212 206 143 S269 120 309 128 S365 40 423 63 S484 85 542 12'
  return (
    <svg className="growth-chart" viewBox="0 0 540 280" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="curve" x2="1" y2="0">
          <stop stopColor="#408aff" /><stop offset=".55" stopColor="#899fff" /><stop offset="1" stopColor="#ad83ff" />
        </linearGradient>
        <linearGradient id="area" x2="0" y2="1">
          <stop stopColor="#8b5cf6" stopOpacity=".45" /><stop offset="1" stopColor="#3b82f6" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="coin" x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="#87c5ff" /><stop offset=".4" stopColor="#4070ff" /><stop offset="1" stopColor="#6239c5" />
        </linearGradient>
        <pattern id="dots" width="18" height="18" patternUnits="userSpaceOnUse">
          <circle cx="1" cy="1" r="1" fill="#829cfe" opacity=".26" />
        </pattern>
      </defs>
      <rect width="540" height="280" fill="url(#dots)" />
      <path d="M0 247 C70 195 107 246 191 214 S265 232 319 176 S423 211 540 114" stroke="#536bb0" strokeDasharray="5 7" strokeWidth="2" />
      <path d={`${line} V280 H0 Z`} fill="url(#area)" />
      <path d={line} stroke="url(#curve)" strokeWidth="4" />
      {[[94, 178], [206, 143], [309, 128], [423, 63]].map(([x, y]) => (
        <g key={x}>
          <path d={`M${x} ${y}V266`} stroke="#a3a6ff" strokeDasharray="3 5" opacity=".55" />
          <circle cx={x} cy={y} r="13" fill="#7691ff" opacity=".23" />
          <circle cx={x} cy={y} r="6" fill="#101838" stroke="#bbccff" strokeWidth="3" />
        </g>
      ))}
      <g transform="translate(423 63) rotate(-12)">
        <circle r="55" fill="#986bff" opacity=".13" />
        <circle r="44" fill="#442bbc" cy="5" />
        <circle r="43" fill="url(#coin)" stroke="#acc7ff" strokeWidth="2" />
        <circle r="34" stroke="white" opacity=".35" />
        <path d="M-11 -17H13M-11 -8H13M-7 -17C10 -17 11 1 -8 1H-11L6 19" stroke="white" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
      </g>
    </svg>
  )
}

export default function AuthLayout({ title, description, children, account = false }) {
  return (
    <div className="auth-page">
      <div className="auth-frame">
        <div className="auth-story">
          <Brand />
          <div className="story-content">
            <p className="story-title">Every rupee,<br /><span>in clear view.</span></p>
            <p className="story-intro">One place to understand your spending and plan what comes next.</p>
            <GrowthChart />
            <ul className="story-features">
              <li><Wallet /> Expenses</li><li><ChartNoAxesColumn /> Budgets</li><li><Target /> Savings goals</li>
            </ul>
          </div>
        </div>
        <section className="auth-panel" aria-labelledby="auth-title">
          {account && <nav aria-label="Account" className="account-nav">
            <NavLink to="/login">Sign In</NavLink>
            <NavLink to="/register">Register</NavLink>
          </nav>}
          <h1 id="auth-title">{title}</h1>
          {description && <p className="auth-description">{description}</p>}
          {account && <GoogleLoginButton />}
          {children}
        </section>
      </div>
    </div>
  )
}
