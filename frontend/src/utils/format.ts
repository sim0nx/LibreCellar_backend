/**
 * Number, currency and date formatting following the browser's locale settings
 * (like the Android app follows the device's), never hardcoded US conventions.
 */

const locale = () => navigator.language || 'en'

// Intl has no region -> currency lookup; covers the euro area and the most common other regions
const REGION_CURRENCY: Record<string, string> = {
  US: 'USD',
  GB: 'GBP',
  CH: 'CHF',
  LI: 'CHF',
  CA: 'CAD',
  AU: 'AUD',
  NZ: 'NZD',
  JP: 'JPY',
  CN: 'CNY',
  IN: 'INR',
  BR: 'BRL',
  MX: 'MXN',
  AR: 'ARS',
  CL: 'CLP',
  ZA: 'ZAR',
  SE: 'SEK',
  NO: 'NOK',
  DK: 'DKK',
  PL: 'PLN',
  CZ: 'CZK',
  HU: 'HUF',
  RO: 'RON',
  BG: 'BGN',
  TR: 'TRY',
  RU: 'RUB',
  UA: 'UAH',
  IL: 'ILS',
  KR: 'KRW',
  SG: 'SGD',
  HK: 'HKD',
  IS: 'ISK',
  RS: 'RSD',
}
const EURO_REGIONS = new Set([
  'AT',
  'BE',
  'HR',
  'CY',
  'EE',
  'FI',
  'FR',
  'DE',
  'GR',
  'IE',
  'IT',
  'LV',
  'LT',
  'LU',
  'MT',
  'NL',
  'PT',
  'SK',
  'SI',
  'ES',
  'MC',
  'SM',
  'VA',
  'AD',
  'ME',
  'XK',
])

/** Currency of the browser's region (e.g. EUR for fr-LU), used as default for new wines. */
export function localCurrency(): string {
  let region: string | undefined
  try {
    region = new Intl.Locale(locale()).maximize().region
  } catch {
    region = undefined
  }
  if (!region) return 'EUR'
  if (EURO_REGIONS.has(region)) return 'EUR'
  return REGION_CURRENCY[region] ?? 'EUR'
}

const COMMON_CURRENCIES = ['EUR', 'USD', 'GBP', 'CHF']

/** Currencies to pick from: the local and common ones first, then all others. */
export function selectableCurrencies(): { code: string; title: string }[] {
  const all =
    typeof Intl.supportedValuesOf === 'function'
      ? Intl.supportedValuesOf('currency')
      : COMMON_CURRENCIES
  const preferred = [...new Set([localCurrency(), ...COMMON_CURRENCIES])]
  const names = new Intl.DisplayNames([locale()], { type: 'currency' })
  return [...preferred, ...all.filter((c) => !preferred.includes(c))].map((code) => ({
    code,
    title: `${code} · ${names.of(code) ?? code}`,
  }))
}

export function formatPrice(value: number, currency?: string | null): string {
  return new Intl.NumberFormat(locale(), {
    style: 'currency',
    currency: currency || localCurrency(),
  }).format(value)
}

/** Without cents, for axis labels, e.g. "€15". */
export function formatWholePrice(value: number, currency?: string | null): string {
  return new Intl.NumberFormat(locale(), {
    style: 'currency',
    currency: currency || localCurrency(),
    maximumFractionDigits: 0,
    minimumFractionDigits: 0,
  }).format(value)
}

/** Short symbol for compact badges, e.g. "€" or "£". */
export function currencySymbol(currency?: string | null): string {
  const part = new Intl.NumberFormat(locale(), {
    style: 'currency',
    currency: currency || localCurrency(),
    currencyDisplay: 'narrowSymbol',
  })
    .formatToParts(0)
    .find((p) => p.type === 'currency')
  return part?.value ?? currency ?? ''
}

export function formatDecimal(value: number, maxFractionDigits = 1): string {
  return new Intl.NumberFormat(locale(), { maximumFractionDigits: maxFractionDigits }).format(value)
}

/** Decimal separator of the browser's locale, e.g. "," or ".". */
export function decimalSeparator(): string {
  return (
    new Intl.NumberFormat(locale()).formatToParts(1.5).find((p) => p.type === 'decimal')?.value ??
    '.'
  )
}

/** Formats a number for an input field: locale decimal separator, no grouping. */
export function formatDecimalInput(value: number | null | undefined): string {
  if (value === null || value === undefined) return ''
  return new Intl.NumberFormat(locale(), { maximumFractionDigits: 2, useGrouping: false }).format(
    value,
  )
}

/**
 * Parses a user-entered decimal number, accepting the locale separator as well as "." or ","
 * typed by habit ("12,5", "12.5", "1.234,50"). Returns null if it is not a number.
 */
export function parseDecimal(text: string): number | null {
  const cleaned = text.trim().replace(/[\s ']/g, '')
  if (!cleaned) return null
  const separators = (cleaned.match(/[.,]/g) ?? []).length
  let normalized = cleaned
  if (separators === 1) normalized = cleaned.replace(',', '.')
  else if (separators > 1) {
    const last = Math.max(cleaned.lastIndexOf('.'), cleaned.lastIndexOf(','))
    normalized = cleaned.slice(0, last).replace(/[.,]/g, '') + '.' + cleaned.slice(last + 1)
  }
  if (!/^-?\d*\.?\d+$|^-?\d+\.$/.test(normalized)) return null
  const value = Number(normalized)
  return Number.isFinite(value) ? value : null
}

/** Timestamps from the backend are UTC; shown in the browser's time zone. */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  return new Intl.DateTimeFormat(locale(), { dateStyle: 'medium', timeStyle: 'short' }).format(
    new Date(iso),
  )
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  return new Intl.DateTimeFormat(locale(), { dateStyle: 'medium' }).format(new Date(iso))
}
