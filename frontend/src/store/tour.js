import { create } from 'zustand'

export const useTour = create((set) => ({
  open: false,
  show: () => set({ open: true }),
  close: () => set({ open: false }),
}))
