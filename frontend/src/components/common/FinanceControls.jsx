import {
  BriefcaseBusiness, Building2, Bus, CalendarSync, ChartNoAxesCombined, CirclePlus, Clapperboard,
  CreditCard, Ellipsis, Gift, GraduationCap, HeartPulse, House, Landmark, Laptop, Percent,
  PiggyBank, Plane, Scissors, ShieldCheck, Shirt, ShoppingBag, ShoppingBasket, Smartphone,
  Tag, Utensils, Wallet, Wifi, Wrench, Zap,
} from 'lucide-react'
import { financeError } from '../../hooks/useFinance'
import { useEffect, useRef } from 'react'

const icons = {
  Wallet, Landmark, PiggyBank, CreditCard, Tag, Gift, BriefcaseBusiness, Building2, Bus,
  CalendarSync, ChartNoAxesCombined, CirclePlus, Clapperboard, Ellipsis, GraduationCap,
  HeartPulse, House, Laptop, Percent, Plane, Scissors, ShieldCheck, Shirt, ShoppingBag,
  ShoppingBasket, Smartphone, Utensils, Wifi, Wrench, Zap,
}

export function RecordIcon({ item }) {
  const Icon = Object.hasOwn(icons, item.icon) ? icons[item.icon] : (item.account_type ? Wallet : Tag)
  return <Icon className="record-icon" aria-hidden="true" size={18} color={item.color || undefined} />
}

export function IconPicker({ value }) {
  return <Field label="Icon">
    <select className="select" name="icon" defaultValue={value || ''}>
      <option value="">Default</option>
      {value && !Object.hasOwn(icons, value) && <option>{value}</option>}
      {Object.keys(icons).map((key) => <option key={key} value={key}>{key.replace(/(?!^)[A-Z]/g, ' $&')}</option>)}
    </select>
  </Field>
}

export function Field({ label, children }) {
  return <label className="field-wrap">{label}{children}</label>
}

export function MoneyInput({ signed, allowZero, ...props }) {
  const nonzero = allowZero ? '' : '(?=.*[1-9])'
  return <input className="input" inputMode="decimal" required
    pattern={`${signed ? '-?' : ''}${nonzero}[0-9]{1,17}(\\.[0-9]{1,2})?`}
    title={`${allowZero ? 'Enter a number' : 'Enter a positive amount'} with up to two decimal places.`}
    {...props} />
}

export function QueryState({ query, label }) {
  if (query.isPending) return <p className="skeleton" role="status">Loading {label}…</p>
  if (query.isError) return <div className="row" role="alert">
    <span>Could not load {label}. {financeError(query.error)}</span>
    <button type="button" className="btn btn-secondary" onClick={() => query.refetch()}>Retry</button>
  </div>
  return null
}

export function Pagination({ data, go }) {
  return <div className="row pagination">
    <span className="muted" role="status">{data.total} records · Page {data.page} of {Math.max(1, data.pages)}</span>
    <div className="row">
      <button type="button" className="btn btn-secondary" disabled={data.page <= 1} onClick={() => go(data.page - 1)}>Previous</button>
      <button type="button" className="btn btn-secondary" disabled={data.page >= data.pages} onClick={() => go(data.page + 1)}>Next</button>
    </div>
  </div>
}

export function RecordRow({ columns, cells }) {
  return <tr>{cells.map((cell, index) => (
    <td key={columns[index]} data-label={columns[index]}><div>{cell}</div></td>
  ))}</tr>
}

export function RecordTable({ label, columns, rows, cells, children }) {
  return <div className="table-wrap">
    <table className="data-table record-table" aria-label={label}>
      <thead><tr>{columns.map((column) => <th scope="col" key={column}>{column}</th>)}</tr></thead>
      <tbody>{children ?? rows.map((item) => (
        <RecordRow key={item.id ?? item.month} columns={columns} cells={cells(item)} />
      ))}</tbody>
    </table>
  </div>
}

export function Stat({ label, value, meta }) {
  return <div className="stat-card">
    <p className="stat-label">{label}</p>
    <p className="stat-value">{value}</p>
    {meta && <p className="stat-meta">{meta}</p>}
  </div>
}

export function Editor({ title, busy, onClose, children }) {
  const panel = useRef(null)
  useEffect(() => {
    panel.current.querySelector('input:not(:disabled), select:not(:disabled)')?.focus()
  }, [])
  return <section ref={panel} className="panel" aria-label={title}
    onKeyDown={(event) => { if (event.key === 'Escape' && !busy) onClose() }}>
    <div className="panel-head">
      <h2 className="panel-title">{title}</h2>
      <button className="btn btn-secondary" disabled={busy} onClick={onClose}>Cancel</button>
    </div>
    {children}
  </section>
}
