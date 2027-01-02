import { Link } from 'react-router-dom'
import { Editor, Field, QueryState, RecordTable } from '../../components/common/FinanceControls'
import { PageHead } from '../../components/common/WorkflowControls'
import { useEditor, useFinanceMutation } from '../../hooks/useFinance'
import { useWorkflow } from '../../hooks/useWorkflow'
import { write } from '../../services/workflows'

export function TagName({ tag }) {
  return <span><span aria-hidden className="tag-dot" style={{ backgroundColor: tag.color || 'var(--ws-muted)' }} />{tag.name}</span>
}

export function TagChoices({ tags, assigned = [], allowArchived }) {
  return <div className="row">
    {tags.filter(t => !t.is_archived || allowArchived || assigned.includes(t.id)).map(tag =>
      <label className="tag-choice" key={tag.id}>
        <input type="checkbox" name="tag" value={tag.id} defaultChecked={assigned.includes(tag.id)} />
        <TagName tag={tag} />{tag.is_archived && ' (archived)'}
      </label>)}
  </div>
}

export function EntryTags({ entry }) {
  const tags = useWorkflow('/tags', { include_archived: true })
  const current = useWorkflow(`/tags/transaction/${entry.id}`)
  const save = useFinanceMutation(tag_ids => write(`/tags/transaction/${entry.id}`, { tag_ids }, 'put'), 'Tags updated.', { invalidate: [['/tags'], [`/tags/transaction/${entry.id}`], ['transactions'], ['transaction'], ['analytics']] })
  return <div className="stack">
    <div className="row"><h3 className="panel-title">Tags</h3><Link className="text-link" to="/tags">Manage tags</Link></div>
    <QueryState query={current} label="assigned tags" />
    <QueryState query={tags} label="tags" />
    {tags.data && current.data && (entry.is_void || !tags.data.length ?
      <div className="row">{current.data.map(tag => <TagName key={tag.id} tag={tag} />)}{!current.data.length && 'No tags'}</div> :
      <form className="row" key={JSON.stringify(current.data)} onSubmit={e => {
        e.preventDefault()
        save.submit(new FormData(e.currentTarget).getAll('tag'))
      }}>
        <TagChoices tags={tags.data} assigned={current.data.map(t => t.id)} />
        <button className="btn btn-secondary" disabled={save.busy}>Save tags</button>
      </form>)}
  </div>
}

export default function Tags() {
  const { editing, open, dismiss } = useEditor()
  const tags = useWorkflow('/tags', { include_archived: true })
  const save = useFinanceMutation(({ id, changes, remove }) => write(id ? `/tags/${id}` : '/tags', changes,
    remove ? 'delete' : id ? 'patch' : 'post'), 'Tags updated.', { onSaved: dismiss, invalidate: [['/tags'], ['transactions'], ['transaction']] })
  return <div className="stack">
    <PageHead title="Tags" description="Group entries across categories without changing their amounts.">
      <button className="btn btn-primary" disabled={!!editing || save.busy} onClick={e => open({}, e.currentTarget)}>Add tag</button>
    </PageHead>
    {editing && <Editor title={editing.id ? 'Edit tag' : 'New tag'} busy={save.busy} onClose={dismiss}>
      <form className="toolbar" onSubmit={e => {
        e.preventDefault()
        save.submit({ id: editing.id, changes: Object.fromEntries(new FormData(e.currentTarget)) })
      }}>
        <Field label="Tag name"><input className="input" name="name" required maxLength={60} pattern="(?=.*\S)[^\|]+" defaultValue={editing.name} /></Field>
        <Field label="Color"><input className="input" name="color" type="color" defaultValue={editing.color || '#4388ce'} /></Field>
        <button className="btn btn-primary" disabled={save.busy}>Save tag</button>
      </form>
    </Editor>}
    <section className="panel stack">
      <h2 className="panel-title">Your tags</h2>
      <QueryState query={tags} label="tags" />
      {tags.data?.length === 0 && <p className="empty">Create a tag, then assign it from your transaction history or details.</p>}
      {tags.data?.length > 0 && <RecordTable label="Tags" rows={tags.data} columns={['Tag', 'Entries', 'Status', 'Actions']}
        cells={tag => [<TagName tag={tag} />, <Link className="text-link" to={`/transactions?tag_id=${tag.id}&include_void=true`}>{tag.usage_count} entries</Link>,
          tag.is_archived ? 'Archived' : 'Active', <div className="row">
            <button className="btn btn-secondary" disabled={!!editing || save.busy} onClick={e => open(tag, e.currentTarget)}>Edit</button>
            <button className="btn btn-secondary" disabled={!!editing || save.busy}
              onClick={() => save.submit({ id: tag.id, changes: { is_archived: !tag.is_archived } })}>{tag.is_archived ? 'Restore' : 'Archive'}</button>
            {!tag.usage_count && <button className="btn btn-danger" disabled={!!editing || save.busy} onClick={() => {
              if (confirm(`Delete unused tag ${tag.name}?`)) save.submit({ id: tag.id, remove: true })
            }}>Delete</button>}
          </div>]} />}
    </section>
  </div>
}
