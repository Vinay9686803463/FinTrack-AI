import { Link } from 'react-router-dom'
import { useFinanceQuery } from '../../hooks/useFinance'
import { finance } from '../../services/financeService'
import { accessReason } from '../assistant/access'
import './insights.css'

const tools = [
  ['/forecast', 'Project cash flow', 'Compare income, expenses and future balances.'],
  ['/anomalies', 'Review spending', 'Check unusual activity and possible duplicates.'],
  ['/savings-insights', 'Explore savings', 'Review estimates and how they were calculated.'],
  ['/receipts', 'Review receipts', 'Enter details manually or choose AI extraction.'],
]

export default function InsightPanel() {
  const status = useFinanceQuery(['ai-status'], finance.aiStatus, { staleTime: 0 })
  const data = status.data
  return <section className="panel stack insight-hub" aria-labelledby="insights-title">
    <div className="panel-head">
      <h2 className="panel-title" id="insights-title">Financial insights</h2>
      <Link className="btn btn-secondary" to="/ai-assistant">Open assistant</Link>
    </div>
    <div className="insight-links">{tools.map(([path, title, detail]) =>
      <Link key={path} to={path}><strong>{title}</strong><span className="muted">{detail}</span></Link>
    )}</div>
    <div className="muted" role="status">
      {status.isError ? <>AI status unavailable. <button className="text-link" onClick={() => status.refetch()}>Retry status</button></>
        : accessReason(data) || <><strong>{data.remaining_today} of {data.daily_limit}</strong> AI requests left today.</>}
      {' '}Forecasts and spending insights work without Gemini.
    </div>
  </section>
}
