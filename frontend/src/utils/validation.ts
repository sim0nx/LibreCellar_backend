// Form rules matching the backend's validation (backend/models.py)

export const emailRule = (v: string | null) =>
  !v?.trim() || /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v.trim()) || 'Enter a valid e-mail address'

export const passwordRules = [
  (v: string) => !!v || 'Required',
  (v: string) => (v?.length ?? 0) >= 8 || 'At least 8 characters',
]

export const usernameRules = [
  (v: string) => !!v?.trim() || 'Required',
  (v: string) =>
    /^[A-Za-z0-9_.@-]{1,64}$/.test(v?.trim() ?? '') || 'Letters, digits and _ . @ - only',
]
