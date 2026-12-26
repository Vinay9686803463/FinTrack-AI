import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import Reports from '../pages/reports/Reports'
import { api } from '../services/api'
import { download } from '../services/workflows'

vi.mock('../hooks/useWorkflow', () => ({ useChoices: () => ({
  accounts: {data: [{id:'bank',name:'Bank',currency:'INR'}]},
  categories: {data: [{id:'cat',name:'Meals',category_type:'EXPENSE'}]},
}) }))
vi.mock('../services/workflows', () => ({download:vi.fn()}))
vi.mock('recharts', async importOriginal => ({
  ...await importOriginal(),
  ResponsiveContainer: ({children}) => <div data-testid="chart">{children}</div>,
}))

function setup(csv=false) {
  const get = vi.spyOn(api,'get').mockResolvedValue({data:{
    currency:'INR', totals:{expenses:'23.00'}, transactions:[],
    sections:[{title:'Category breakdown', dimension:'Category', fields:['Spent'], rows:[{label:'Meals',Spent:'23.00'}]}],
  }})
  render(<MemoryRouter><QueryClientProvider client={new QueryClient()}><Reports csv={csv}/></QueryClientProvider></MemoryRouter>)
  return get
}
const choose = (label,value) => fireEvent.change(screen.getByRole('combobox',{name:label}), {target:{value}})

describe('Reports', () => {
  it('renders a chart with a keyboard-accessible table and exact amounts',async () => {
    setup()
    expect(await screen.findByRole('table',{name:/Category breakdown/})).toBeVisible()
    expect(screen.getByRole('region',{name:'Category breakdown'})).toHaveAttribute('tabindex','0')
    expect(screen.getByRole('cell',{name:'23.00'})).toBeVisible()
    expect(screen.getByTestId('chart')).toBeVisible()
    expect(screen.getByText('No records for this report.')).toBeVisible()
  })
  it('requests filtered annual data and restricts snapshots',async () => {
    const get=setup()
    choose('Report','annual')
    fireEvent.change(screen.getByLabelText('Report year'),{target:{value:'2024'}})
    choose('Account','bank')
    choose('Category','cat')
    await waitFor(()=>expect(get.mock.lastCall[0]).toContain('end_date=2024-12-31'))
    for(const param of ['account_id=bank','category_id=cat','currency=INR']) expect(get.mock.lastCall[0]).toContain(param)
    choose('Report','goals')
    expect(screen.getByLabelText('Account')).toBeDisabled()
    expect(get.mock.lastCall[0]).not.toContain('account_id')
    await screen.findByText('Meals',{selector:'th'})
  })
  it('shows loading then restores a failed preview on retry',async () => {
    const get=setup()
    expect(screen.getByText('Loading preview…')).toBeVisible()
    get.mockRejectedValueOnce(new Error('offline'))
    choose('Report','categories')
    fireEvent.click(await screen.findByRole('button',{name:'Retry'}))
    expect(await screen.findByRole('cell',{name:'23.00'})).toBeVisible()
  })
  it('disables custom PDF until both dates are set',() => {
    setup()
    choose('Report','custom')
    expect(screen.getByRole('button',{name:'Download PDF'})).toBeDisabled()
  })
  it.each([['CSV','exports'],['XLSX','exports-xlsx']])('requests %s for the selected dataset',async (format,path)=>{
    setup(true)
    download.mockRejectedValueOnce(new Error('offline'))
    choose('Dataset','expenses')
    fireEvent.click(screen.getByRole('button',{name:'Download '+format}))
    await waitFor(()=>expect(download).toHaveBeenCalledWith('/'+path+'/expenses',expect.any(Object),expect.any(AbortSignal)))
  })
})

const previewData = {
  report: 'monthly',
  currency: 'INR',
  start_date: '2026-01-01',
  end_date: '2026-01-31',
  totals: { income: '1000.00', expenses: '200.00', net_savings: '800.00', transactions: '2' },
  transactions: [{ date: '2026-01-10', type: 'EXPENSE', title: 'Food', account: 'Bank', amount: '200.00', currency: 'INR' }],
}

describe('Reports', () => {
  it('renders preview summary, chart and table', async () => {
    const get = setup()
    get.mockResolvedValueOnce({data:previewData})
    choose("Report","statement")
    await screen.findByRole("cell",{name:"Food"})
    expect(screen.getByRole('heading', { name: /financial reports/i })).toBeInTheDocument()
    expect(screen.getByText('Preview')).toBeInTheDocument()
    expect(screen.getByText('Income')).toBeInTheDocument()
    expect(screen.getAllByText('INR 200.00').length).toBeGreaterThan(0)
    expect(screen.getByText('Food')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /refresh preview/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /download pdf/i })).toBeInTheDocument()
  })

  it('renders CSV export mode', () => {
    setup(true)
    expect(screen.getByRole('heading', { name: /export data/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /download csv/i })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /download xlsx/i })).toBeInTheDocument()
  })
})
