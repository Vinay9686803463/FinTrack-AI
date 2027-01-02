import { useEffect, useRef, useState } from 'react'
import { Download } from 'lucide-react'
import toast from 'react-hot-toast'
import { financeError } from '../../hooks/useFinance'
import { download } from '../../services/workflows'
import { useAuthStore } from '../../store/authStore'
import { Field, QueryState } from './FinanceControls'

export function DownloadButton({ path, filters, children, disabled }) {
  const task = useRef(null)
  const [busy, setBusy] = useState(false)
  useEffect(() => () => task.current?.abort(), [])
  async function save() {
    if (task.current) return
    const generation = useAuthStore.getState().generation
    const controller = new AbortController()
    task.current = controller
    setBusy(true)
    const current = () => !controller.signal.aborted && useAuthStore.getState().generation === generation
    try {
      const { blob, filename } = await download(path, filters, controller.signal)
      if (!current()) return
      const link = document.createElement('a')
      link.href = URL.createObjectURL(blob)
      link.download = filename
      link.rel = 'noopener'
      link.style.display = 'none'
      document.body.append(link)
      link.click()
      window.setTimeout(() => {
        link.remove()
        URL.revokeObjectURL(link.href)
      }, 60000)
      toast.success('Download ready.')
    } catch (error) {
      if (current() && !controller.signal.aborted) {
        console.error('fintrack:download-failed', error?.message || String(error))
        toast.error(financeError(error))
      }
    } finally {
      task.current = null
      setBusy(false)
    }
  }
  return <button type="button" className="btn btn-secondary" onClick={save} disabled={disabled || busy}>
    <Download size={16} aria-hidden />{busy ? 'Preparing…' : children}
  </button>
}

export function ChoiceState({ accounts, categories }) {
  return <><QueryState query={accounts} label="accounts" /><QueryState query={categories} label="categories" /></>
}

export function Select({ label, options, empty, ...props }) {
  return <Field label={label}>
    <select className="select" {...props}>
      {empty && <option value="">{empty}</option>}
      {options.map(o => <option key={o.id ?? o} value={o.id ?? o}>{o.name ?? o.replaceAll('_', ' ')}</option>)}
    </select>
  </Field>
}

export function PageHead({ title, description, children }) {
  return <div className="page-head">
    <div><h1 className="page-title">{title}</h1><p className="page-sub">{description}</p></div>
    {children}
  </div>
}
