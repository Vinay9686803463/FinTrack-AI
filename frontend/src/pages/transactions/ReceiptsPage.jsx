import Receipts from './Receipts'

export default function ReceiptsPage() {
  return <div className="stack">
    <div className="page-head">
      <div>
        <h1 className="page-title">Receipts</h1>
        <p className="page-sub">Upload receipts, review extracted details, and create transactions explicitly.</p>
      </div>
    </div>
    <Receipts />
  </div>
}
