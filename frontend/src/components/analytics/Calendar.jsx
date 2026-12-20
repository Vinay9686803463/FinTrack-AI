import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { civil, expenseLink } from '../../utils/analytics'
import { formatMoney } from '../../utils/money'

const weekdays = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']

export default function Calendar({ data }) {
  const { window: w, calendar } = data
  const [params, setParams] = useSearchParams()
  const [active, setActive] = useState(null)
  const months = Object.groupBy(calendar, (d) => d.day.slice(0, 7))
  const selected = months[params.get('calendar')] ? params.get('calendar') : w.end.slice(0, 7)
  const days = months[selected]
  const max = Math.max(...days.map((d) => Number(d.expenses)))
  const describe = (d) => `${civil(d.day)} · ${formatMoney(d.expenses, w.currency)} · ${d.count} expense${d.count === 1 ? '' : 's'}`
  const hovered = days.find((d) => d.day === active)
  return <section className="panel calendar-plot" aria-label="Daily expense calendar">
    <div className="panel-head">
      <h2 className="panel-title">Daily expenses</h2>
      <select className="select" aria-label="Calendar month and year" value={selected} onChange={(e) => {
        const next = new URLSearchParams(params)
        next.set('calendar', e.target.value)
        setParams(next)
      }}>
        {Object.keys(months).map((month) => <option key={month} value={month}>{civil(`${month}-01`, 'month')}</option>)}
      </select>
    </div>
    <div className="calendar-grid" onMouseLeave={() => setActive(null)}>
      {weekdays.map((d) => <span key={d} aria-hidden="true">{d}</span>)}
      {days.map((d, index) => {
        const level = d.count ? Math.ceil(Number(d.expenses) / max * 4) : 0
        const column = 1 + (new Date(`${d.day}T00:00:00Z`).getUTCDay() + 6) % 7
        return <Link key={d.day} style={{ gridColumnStart: index === 0 ? column : undefined }}
          className={`heat-${level}`} aria-label={describe(d)} title={describe(d)}
          onMouseEnter={() => setActive(d.day)} onFocus={() => setActive(d.day)} onBlur={() => setActive(null)}
          to={expenseLink(w, w.category_id, d.day)}>{Number(d.day.slice(-2))}</Link>
      })}
    </div>
    <div className="heat-key">None {[0, 1, 2, 3, 4].map((n) => <i key={n} className={`heat-${n}`} />)}
      {max ? `Up to ${formatMoney(days.find((d) => Number(d.expenses) === max).expenses, w.currency)}` : 'Higher spending'}
    </div>
    <p className="plot-note" role="status">{hovered ? describe(hovered) : max
      ? 'Select a date to review expenses.' : 'No expenses recorded on these dates.'}</p>
  </section>
}
