import { motion, useReducedMotion } from 'framer-motion'
import { ArrowLeft, ArrowRight, ChartPie, ScanLine, Target, X } from 'lucide-react'
import { useLayoutEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useTour } from '../../store/tour'

const steps = [
  {
    icon: ScanLine,
    title: 'Bring spending into one view',
    text: 'Add income and expenses by hand or scan a receipt. Review the suggested category before saving an entry.',
  },
  {
    icon: ChartPie,
    title: 'Give each category a budget',
    text: 'Set a monthly limit for things like groceries or transport. See what’s left and get a heads-up as you approach your limit.',
  },
  {
    icon: Target,
    title: 'Plan your next savings goal',
    text: 'Choose a target and a date. With your permission, AI can suggest where you could cut spending to reach it sooner.',
  },
]

export default function ProductTour() {
  const dialog = useRef(null)
  const navigate = useNavigate()
  const close = useTour((state) => state.close)
  const reducedMotion = useReducedMotion()
  const [index, setIndex] = useState(0)
  const { icon: Icon, title, text } = steps[index]

  const last = index === steps.length - 1

  useLayoutEffect(() => {
    const element = dialog.current
    element.showModal()
    // Close while the dialog is still mounted to restore focus to its opener.
    return () => element.close()
  }, [])

  function advance() {
    if (!last) return setIndex(index + 1)
    close()
    navigate('/register')
  }

  return (
    <dialog
      ref={dialog}
      aria-label="How FinTrack AI works"
      onCancel={close}
      className="tour-dialog"
    >
      <div className="flex items-center justify-between">
        <span className="text-sm text-muted">Product preview · {index + 1} of {steps.length}</span>
        <button type="button" onClick={close} className="icon-button" aria-label="Close preview">
          <X size={20} />
        </button>
      </div>
      <div aria-live="polite" aria-atomic="true">
        <motion.div
          key={index}
          initial={reducedMotion ? false : { opacity: 0, y: 6 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.2 }}
          className="my-6 min-h-52"
        >
          <Icon className="mb-6 text-blue-400" size={40} strokeWidth={1.5} />
          <h2 className="mb-3 text-2xl font-semibold">{title}</h2>
          <p className="leading-relaxed text-muted">{text}</p>
        </motion.div>
      </div>
      <div className="flex items-center justify-between gap-3">
        <button type="button" className="button secondary" onClick={index ? () => setIndex(index - 1) : close}>
          {index ? <><ArrowLeft size={16} /> Back</> : 'Close'}
        </button>
        <button type="button" className="button primary" onClick={advance}>
          {last ? 'Get Started' : 'Next'} <ArrowRight size={16} />
        </button>
      </div>
    </dialog>
  )
}
