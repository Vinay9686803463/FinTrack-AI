import { useEffect, useId, useRef } from 'react'
import { financeError, useFinanceMutation } from '../../hooks/useFinance'
import { QueryState } from '../common/FinanceControls'

export function PlanningDialog({ title, close, action, children, onSubmit, mutation, disabled, error }) {
  const dialog = useRef(null)
  const label = useId()
  useEffect(() => {
    const node = dialog.current
    node.showModal()
    node.querySelector('input:not(:disabled), select:not(:disabled)')?.focus()
    return () => node.close()
  }, [])
  return <dialog ref={dialog} className="panel planning-dialog" aria-labelledby={label}
    onCancel={e => { e.preventDefault(); if (!mutation.busy) close() }}>
    <h2 className="panel-title" id={label}>{title}</h2>
    <form onSubmit={e => { e.preventDefault(); onSubmit(new FormData(e.currentTarget)) }}>
      {children}
      {(error || mutation.error) && <p className="amount-expense" role="alert">
        {error || financeError(mutation.error)}
      </p>}
      <div className="form-actions">
        <button type="button" className="btn btn-secondary" onClick={close} disabled={mutation.busy}>Cancel</button>
        <button className="btn btn-primary" disabled={disabled || mutation.busy}>{mutation.busy ? 'Saving…' : action}</button>
      </div>
    </form>
  </dialog>
}

export function ConfirmPlan({ title, action, close, save, message, children }) {
  const mutation = useFinanceMutation(save, message, close)
  return <PlanningDialog title={title} action={action} close={close} mutation={mutation} onSubmit={() => mutation.submit()}>
    <p>{children}</p>
  </PlanningDialog>
}

export function PlanMeter({ label, value, over }) {
  return <div className="plan-meter">
    <progress className={over ? 'over' : ''} max="100" value={Math.min(100, Number(value))}
      aria-label={label} aria-valuetext={`${value}%`} />
    <strong className={over ? 'amount-expense' : ''}>{value}%</strong>
  </div>
}

export function MorePages({ size = 50, page, setPage, rows }) {
  if (page === 1 && rows?.length !== size) return null
  return <div className="row pagination">
    <button type="button" className="btn btn-secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button>
    <span role="status">Page {page}</span>
    <button type="button" className="btn btn-secondary" disabled={rows?.length !== size || page >= 1000}
      onClick={() => setPage(page + 1)}>Next</button>
  </div>
}

export function PlanList({ plan, label, empty, children }) {
  const heading = useRef(null)
  const opener = useRef(null)
  const { id, valid, detail, list, select } = plan
  useEffect(() => {
    if (id) heading.current?.focus()
    else if (opener.current) {
      const buttons = heading.current?.closest('section')?.querySelectorAll('[data-detail]')
      const trigger = Array.from(buttons || []).find(button => button.dataset.detail === opener.current)
      ;(trigger || heading.current)?.focus()
      opener.current = null
    }
  }, [id])
  const rows = id ? (valid && detail.data ? [detail.data] : []) : list.data
  return <section className="stack">
    <div className="page-head">
      <h2 tabIndex="-1" ref={heading} className="panel-title">{id ? `${label} details` : `Your ${label.toLowerCase()}s`}</h2>
      {id ? <button className="btn btn-secondary" onClick={() => select(null)}>Back to list</button> :
        <label className="row"><input type="checkbox" checked={plan.showArchived} onChange={plan.toggleArchived} />Show archived</label>}
    </div>
    {id && !valid ? <p role="alert">Invalid record link.</p> :
      <QueryState query={id ? detail : list} label={id ? 'details' : `${label.toLowerCase()}s`} />}
    {!id && rows?.length === 0 && <p className="empty">{plan.page === 1 ? empty : 'No more records.'}</p>}
    <div className={id ? 'stack' : 'grid-cards overview'}>
      {rows?.map(item => <article key={item.id} className="panel stack" aria-label={item.name || item.title}>
        {children(item, id ? null : <button className="btn btn-secondary" data-detail={item.id} onClick={() => {
          opener.current = item.id
          select(item.id)
        }}>Details</button>)}
      </article>)}
    </div>
    {!id && <MorePages rows={rows} page={plan.page} setPage={plan.setPage} />}
  </section>
}
