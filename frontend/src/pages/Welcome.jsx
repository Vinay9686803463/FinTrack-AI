import { ArrowRight, BrainCircuit, ChartPie, CirclePlay, Plus, Sparkles, Target, Wallet } from 'lucide-react'
import { lazy, Suspense } from 'react'
import { Link } from 'react-router-dom'
import DashboardPreview from '../components/dashboard/DashboardPreview'
import { useTour } from '../store/tour'

const ProductTour = lazy(() => import('../components/common/ProductTour'))

const features = [
  { icon: Wallet, title: 'Expense tracking', text: 'See where your money goes across accounts and categories.' },
  { icon: ChartPie, title: 'Smart budgets', text: 'Set monthly limits and catch overspending early.' },
  { icon: Target, title: 'Savings goals', text: 'Set a target and track your progress, rupee by rupee.' },
  { icon: BrainCircuit, title: 'AI insights', text: 'Spot patterns in your spending and find new ways to save.' },
]

const questions = [
  {
    title: 'What can I try in the preview?',
    answer: 'Change the time range on the chart, hide example amounts, or take the product tour. The dashboard is an illustration. You can create an account and sign in. Financial tracking is coming later.',
  },
  {
    title: 'Which currency does FinTrack AI use?',
    answer: 'Indian rupees (INR) are the default. Amounts use Indian digit grouping, so one lakh rupees appears as ₹1,00,000.',
  },
  {
    title: 'How will AI use my financial data?',
    answer: 'AI features will be optional. FinTrack AI will ask for your consent before sharing any financial data with an external AI service. This preview sends no financial data.',
  },
]

function Linework() {
  return (
    <svg viewBox="0 0 1000 600" className="linework" aria-hidden="true" fill="none">
      <defs>
        <linearGradient id="wave-ink">
          <stop stopColor="#3b82f6" stopOpacity="0" />
          <stop offset=".34" stopColor="#3b82f6" stopOpacity=".4" />
          <stop offset=".78" stopColor="#8b5cf6" stopOpacity=".6" />
          <stop offset="1" stopColor="#8b5cf6" stopOpacity=".1" />
        </linearGradient>
      </defs>
      <g stroke="url(#wave-ink)" strokeWidth=".8">
        {Array.from({ length: 32 }, (_, i) => (
          <path key={i} d={`M0 ${495 - i * 6} C285 ${520 + i * 8} 365 ${105 - i * 3} 595 ${285 + i * 3} S855 ${120 + i * 8} 1050 ${75 + i * 9}`} />
        ))}
      </g>
    </svg>
  )
}

export default function Welcome() {
  const { open, show } = useTour()

  return (
    <>
      <div className="hero">
        <div className="wrap hero-layout">
          <div className="hero-copy">
            <p className="eyebrow"><Sparkles size={18} /> AI-powered personal finance</p>
            <h1>Every rupee,<br /><span>in clear view.</span></h1>
            <p className="intro">
              Track expenses, plan budgets, and grow your savings with personalized AI insights.
            </p>
            <div className="hero-actions flex items-center gap-4">
              <Link className="button primary" to="/register">Get Started <ArrowRight size={20} /></Link>
              <button type="button" className="button secondary" onClick={show} aria-haspopup="dialog">
                <CirclePlay size={20} /> How it works
              </button>
            </div>
          </div>
          <div className="hero-art">
            <Linework />
            <DashboardPreview />
          </div>
        </div>
      </div>
      <section id="features" tabIndex={-1} aria-labelledby="feature-title" className="wrap">
        <h2 id="feature-title" className="sr-only">Planned features</h2>
        <div className="features">
          {features.map(({ icon: Icon, title, text }) => (
            <article className="feature" key={title}>
              <span className="feature-icon"><Icon size={24} strokeWidth={1.8} /></span>
              <h3>{title}</h3>
              <p>{text}</p>
            </article>
          ))}
        </div>
      </section>
      <section id="faq" tabIndex={-1} aria-labelledby="faq-title" className="wrap faq">
        <h2 id="faq-title">Frequently asked questions</h2>
        <div>
          {questions.map(({ title, answer }) => (
            <details key={title} name="faq">
              <summary>{title} <Plus size={20} /></summary>
              <p>{answer}</p>
            </details>
          ))}
        </div>
      </section>
      {open && (
        <Suspense fallback={<p role="status" className="fixed bottom-6 self-center">Loading preview…</p>}>
          <ProductTour />
        </Suspense>
      )}
    </>
  )
}
