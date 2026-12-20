import { useState } from 'react'
import { ArrowDownLeft, ArrowUpRight, ChevronDown, Eye, EyeOff, TrendingUp } from 'lucide-react'
import { formatWholeRupees } from '../../utils/currency'
import BalanceChart from './BalanceChart'
import CardArtwork from './CardArtwork'
import '../../styles/preview.css'

// Static artwork only. The ranges select different drawings, never ledger entries.
const periods = {
  'Last month': {
    change: '4.2%',
    labels: ['1 Jun', '7 Jun', '13 Jun', '19 Jun', '25 Jun', '30 Jun'],
    profile: [102, 98, 78, 90, 85, 60, 65, 71, 54, 28, 44, 36, 20, 34, 11],
  },
  'Last 6 months': {
    change: '12.8%',
    labels: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun'],
    profile: [108, 98, 81, 86, 93, 72, 64, 41, 47, 66, 58, 63, 36, 30, 17, 28, 35, 20, 9],
  },
  'Last year': {
    change: '21.6%',
    labels: ['Jul', 'Sep', 'Nov', 'Jan', 'Mar', 'Jun'],
    profile: [113, 88, 92, 70, 73, 88, 63, 48, 64, 44, 49, 38, 45, 24, 32, 12],
  },
}

function SavingsGoal({ hidden }) {
  return (
    <div className="savings-note">
      <div className="goal-ring">
        <svg viewBox="0 0 64 64" aria-hidden="true">
          <defs>
            <linearGradient id="goal-ink" x1="0" y1="1" x2=".8" y2="0">
              <stop stopColor="#4189ff" />
              <stop offset="1" stopColor="#ad78ff" />
            </linearGradient>
          </defs>
          <circle cx="32" cy="32" r="28" fill="none" stroke="#2a344e" strokeWidth="6" />
          <circle
            cx="32" cy="32" r="28" fill="none" stroke="url(#goal-ink)" strokeWidth="6"
            pathLength="100" strokeDasharray="76 100" strokeLinecap="round" transform="rotate(-90 32 32)"
          />
        </svg>
        <span>76%</span>
      </div>
      <div>
        <p>Savings goal</p>
        <strong>{hidden ? '••••••' : formatWholeRupees('38000')}</strong>
      </div>
    </div>
  )
}

export default function DashboardPreview() {
  const [range, setRange] = useState('Last 6 months')
  const [hidden, setHidden] = useState(false)
  const { profile, labels, change } = periods[range]

  return (
    <figure className="dashboard-preview" aria-label="Illustrative dashboard, not personal account data">
      <CardArtwork />
      <div className="balance-panel">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1">
            <p>Total balance</p>
            <button
              type="button"
              className="visibility-toggle"
              aria-label={hidden ? 'Show example amounts' : 'Hide example amounts'}
              onClick={() => setHidden(!hidden)}
            >
              {hidden ? <EyeOff /> : <Eye />}
            </button>
          </div>
          <div className="period-picker">
            <select aria-label="Chart period" value={range} onChange={(event) => setRange(event.target.value)}>
              {Object.keys(periods).map((period) => <option key={period}>{period}</option>)}
            </select>
            <ChevronDown aria-hidden="true" />
          </div>
        </div>
        <div className="balance-amount">
          <span>{hidden ? '•••••••' : <>{formatWholeRupees('124850')}<span>.00</span></>}</span>
          <span className="gain" aria-live="polite">
            <TrendingUp aria-hidden="true" /> +{change}
          </span>
        </div>
        <BalanceChart profile={profile} labels={labels} />
        <div className="summary-row">
          <div>
            <span className="income-icon"><ArrowDownLeft /></span>
            <div>
              <p>Income</p>
              <strong>{hidden ? '••••••' : formatWholeRupees('68500')}</strong>
            </div>
          </div>
          <div>
            <span className="expense-icon"><ArrowUpRight /></span>
            <div>
              <p>Expenses</p>
              <strong>{hidden ? '••••••' : formatWholeRupees('32750')}</strong>
            </div>
          </div>
        </div>
      </div>
      <SavingsGoal hidden={hidden} />
      <figcaption>Dashboard preview</figcaption>
    </figure>
  )
}
