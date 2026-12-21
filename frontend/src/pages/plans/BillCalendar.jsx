import { useState } from 'react'
import { Field, QueryState } from '../../components/common/FinanceControls'
import { useWorkflow } from '../../hooks/useWorkflow'

export default function BillCalendar({ today, filter, selected }) {
  const [month, setMonth] = useState((selected || today).slice(0, 7))
  const start = `${month}-01`
  const days = useWorkflow('/bills/calendar', { month: start })
  const first = new Date(`${start}T00:00:00Z`)
  const count = new Date(Date.UTC(first.getUTCFullYear(), first.getUTCMonth() + 1, 0)).getUTCDate()
  return <section className="panel stack">
    <div className="page-head">
      <div><h2 className="panel-title">Bill calendar</h2><p className="page-sub">Select a date to review bills due that day.</p></div>
      <Field label="Calendar month"><input type="month" className="input" value={month} min="1900-01" max="2200-12"
        onChange={e => { if (e.target.value && e.target.validity.valid) setMonth(e.target.value) }} /></Field>
    </div>
    <QueryState query={days} label="calendar" />
    <div className="bill-calendar">
      {['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map(d => <span key={d}>{d}</span>)}
      {Array.from({ length: count }, (_, i) => {
        const date = `${month}-${String(i + 1).padStart(2, '0')}`
        const total = days.data?.[date] || 0
        return <button key={date} type="button"
          aria-current={date === today ? 'date' : undefined} aria-pressed={selected === date}
          style={i === 0 ? { gridColumnStart: first.getUTCDay() + 1 } : undefined}
          onClick={() => filter(selected === date ? {} : { date_from: date, date_to: date })}>
          {i + 1}<span className="sr-only"> {first.toLocaleDateString('en', { month: 'long', year: 'numeric', timeZone: 'UTC' })}, </span>
          {total > 0 ? <strong>{total}</strong> : <span className="sr-only">0</span>}
          <span className="sr-only"> bills</span>
        </button>
      })}
    </div>
  </section>
}
