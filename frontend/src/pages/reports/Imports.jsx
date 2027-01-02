import { useState } from 'react'
import { Field, Pagination, QueryState, RecordTable } from '../../components/common/FinanceControls'
import { ChoiceState, DownloadButton, PageHead, Select } from '../../components/common/WorkflowControls'
import { useChoices, useWorkflow } from '../../hooks/useWorkflow'
import { useFinanceMutation } from '../../hooks/useFinance'
import { write } from '../../services/workflows'

const columns = ['date', 'type', 'amount', 'currency', 'description', 'account', 'category', 'reference', 'tags']

function Mappings({ result, accounts, categories, mapping }) {
  const options = {
    accounts: accounts.filter(a => a.is_active).map(a => ({ id: a.id, name: `${a.name} · ${a.currency}` })),
    categories: categories.filter(c => c.is_active).map(c => ({ id: c.id, name: `${c.name} · ${c.category_type}` })),
  }
  return <details open={result.missing.length > 0 || result.rows.some(r => r.error)}>
    <summary>Map columns, accounts and categories</summary>
    <div className="toolbar preference-list">
      {columns.map(key => <Select key={key} label={`Column: ${key}`} name={`column:${key}`}
        options={result.headers} empty="Match by header" defaultValue={mapping.columns?.[key] || ''} />)}
      {['account', 'category'].map(key => {
        const group = key === 'account' ? 'accounts' : 'categories'
        const names = [...new Set(result.rows.map(row => row[key]))]
        return names.map(name => <Select key={`${group}:${name}`} label={`${key}: ${name || '(blank)'}`}
          name={`${group}:${name}`} empty="Match by name" options={options[group]} defaultValue={mapping[group]?.[name] || ''} />)
      })}
    </div>
  </details>
}

function Review({ result, onComplete }) {
  const [choices, setChoices] = useState({})
  const [overrides, setOverrides] = useState({})
  const counts = Object.groupBy(result.rows, row => row.status)
  const confirmBatch = useFinanceMutation(data => write(`/imports/${result.id}/confirm`, data), 'Import confirmed.', { onSaved: onComplete, invalidate: [['/imports'], ['transactions'], ['transaction'], ['accounts'], ['summary'], ['monthly'], ['breakdown'], ['analytics']] })
  const pick = r => choices[r.number] || (r.status === 'READY' ? 'import' : ['INVALID', 'EXACT'].includes(r.status) ? 'skip' : '')
  const pending = result.rows.some(r => !pick(r))
  const selected = result.rows.filter(r => pick(r) === 'import')
  const suggested = result.rows.filter(r => r.suggested_category_id && !r.error)
  function applyAllSuggestions() {
    if (!confirm(`Apply ${suggested.length} category suggestion(s)? You can still change decisions before import.`)) return
    const next = { ...overrides }
    for (const row of suggested) next[row.number] = row.suggested_category_id
    setOverrides(next)
  }
  function submit() {
    if (!confirm(`Record ${selected.length} entries and skip ${result.rows.length - selected.length}? This changes your balances.`)) return
    const category_overrides = {}
    for (const row of selected) if (overrides[row.number]) category_overrides[row.number] = overrides[row.number]
    confirmBatch.submit({
      skip: result.rows.filter(r => pick(r) === 'skip').map(r => r.number),
      import_possible: selected.filter(r => r.status === 'POSSIBLE').map(r => r.number),
      category_overrides,
    })
  }
  return <section className="panel stack">
    <h2 className="panel-title">Review {result.rows.length} rows</h2>
    {result.seen_file && <p role="alert">You previously confirmed this file. Check for repeated entries.</p>}
    <p className="muted">{Object.entries(counts).map(([key, rows]) => `${rows.length} ${key.toLowerCase()}`).join(' · ')}</p>
    <p>Errors and matching references will be skipped. Category suggestions are deterministic and never applied automatically.</p>
    {suggested.length > 0 && <div className="row">
      <button className="btn btn-secondary" type="button" onClick={applyAllSuggestions}>Apply {suggested.length} suggestion(s)</button>
      <span className="muted">Review each suggestion before confirming.</span>
    </div>}
    <div className="import-preview" tabIndex={0} role="region" aria-label="Preview entries">
      <RecordTable label="CSV preview" rows={result.rows.map(r => ({ ...r, id: r.number }))}
        columns={['Row', 'Date', 'Details', 'Amount', 'Account', 'Suggestion', 'Review', 'Action']} cells={r => [
          r.number, r.date, [r.description, r.reference, r.tags].filter(Boolean).join(' · '),
          `${r.type} ${r.currency} ${r.amount}`, `${r.account} · ${r.category}`,
          r.suggested_category_name ? <div>
            <div>{r.suggested_category_name} ({r.suggestion_confidence}, {r.suggestion_source})</div>
            <div className="muted">{r.suggestion_explanation}</div>
            <label className="row"><input type="checkbox" checked={overrides[r.number] === r.suggested_category_id} onChange={(e) => setOverrides({ ...overrides, [r.number]: e.target.checked ? r.suggested_category_id : undefined })} /> Use suggestion</label>
          </div> : '—',
          r.error || r.status,
          ['INVALID', 'EXACT'].includes(r.status) ? 'Skip' :
            <select aria-label={`Decision for row ${r.number}`} className="select" disabled={confirmBatch.busy}
              value={pick(r)} onChange={e => setChoices({ ...choices, [r.number]: e.target.value })}>
              {r.status === 'POSSIBLE' && <option value="">Choose…</option>}
              <option value="skip">Skip</option><option value="import">Import</option>
            </select>,
        ]} />
    </div>
    <div className="row">
      <button className="btn btn-primary" disabled={confirmBatch.busy || pending || !selected.length} onClick={submit}>
        Confirm import ({selected.length})
      </button>
      <DownloadButton path={`/imports/${result.id}/errors`}>Download review CSV</DownloadButton>
    </div>
  </section>
}

function ImportHistory() {
  const [page, setPage] = useState(1)
  const batches = useWorkflow('/imports', { page })
  return <section className="panel stack">
    <h2 className="panel-title">Import history</h2>
    <QueryState query={batches} label="imports" />
    {batches.data?.total === 0 && <p className="empty">No previous imports.</p>}
    {batches.data?.total > 0 && <>
      <RecordTable label="Import history" rows={batches.data.items} columns={['File', 'Date', 'Status', 'Rows', 'Review']}
        cells={b => [b.file_name, new Date(b.created_at).toLocaleDateString(), b.status, b.summary || `${b.total_rows} in preview`,
          <DownloadButton path={`/imports/${b.id}/errors`}>Row results</DownloadButton>]} />
      <Pagination data={batches.data} go={setPage} />
    </>}
  </section>
}

export default function Imports() {
  const { accounts, categories } = useChoices()
  const [result, setResult] = useState(null)
  const [mapping, setMapping] = useState({})
  const [completed, setCompleted] = useState(null)
  const [changed, setChanged] = useState(false)
  const preview = useFinanceMutation(data => write('/imports/preview', data), null, { invalidate: [], onSaved: data => {
    setResult(data)
    setChanged(false)
  } })
  function submit(event) {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    const values = prefix => Object.fromEntries([...fields].filter(([k, v]) => k.startsWith(prefix) && v)
      .map(([k, v]) => [k.slice(prefix.length), v]))
    const options = { columns: values('column:'), accounts: values('accounts:'), categories: values('categories:') }
    setMapping(options)
    const data = new FormData()
    data.set('file', fields.get('file'))
    data.set('mapping', JSON.stringify(options))
    preview.submit(data)
  }
  return <div className="stack">
    <PageHead title="Import transactions" description="Preview up to 500 entries from a UTF-8 CSV (512 KiB).">
      <DownloadButton path="/imports/template">Download template</DownloadButton>
    </PageHead>
    <section className="panel stack">
      <h2 className="panel-title">Choose a file</h2>
      <p className="muted">Use YYYY-MM-DD, INCOME or EXPENSE, positive amounts and the account currency. References and existing tags (separated by |) are optional.</p>
      <ChoiceState accounts={accounts} categories={categories} />
      <form onSubmit={submit} onChange={() => setChanged(true)}>
        <fieldset className="stack" disabled={preview.busy}>
          <Field label="CSV file"><input key={completed?.id || 'file'} type="file" className="input" accept=".csv,text/csv" required name="file"
            onChange={() => { setResult(null); setMapping({}) }} /></Field>
          {result?.missing.length > 0 && <p role="alert">Map the missing columns: {result.missing.join(', ')}.</p>}
          {result && <Mappings result={result} mapping={mapping} accounts={accounts.data} categories={categories.data} />}
          <div><button className="btn btn-primary" disabled={!accounts.data || !categories.data}>
            {preview.busy ? 'Checking…' : result ? 'Update preview' : 'Preview CSV'}
          </button></div>
        </fieldset>
      </form>
      {completed && !result && <p role="status">{completed.file_name}: {completed.summary}</p>}
    </section>
    {result?.id && !changed && !preview.busy && <Review key={result.id} result={result}
      onComplete={batch => { setResult(null); setCompleted(batch) }} />}
    <ImportHistory />
  </div>
}
