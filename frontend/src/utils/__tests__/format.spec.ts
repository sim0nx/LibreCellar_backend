import { afterEach, describe, expect, it, vi } from 'vitest'

import { formatDecimalInput, formatPrice, localCurrency, parseDecimal } from '../format'
import { tierSymbol } from '../labels'

function useLanguage(language: string) {
  vi.spyOn(navigator, 'language', 'get').mockReturnValue(language)
}

afterEach(() => vi.restoreAllMocks())

describe('parseDecimal', () => {
  it('accepts comma and dot decimals', () => {
    expect(parseDecimal('12,5')).toBe(12.5)
    expect(parseDecimal(' 12.5 ')).toBe(12.5)
    expect(parseDecimal('1.234,50')).toBe(1234.5)
    expect(parseDecimal('1,234.50')).toBe(1234.5)
    expect(parseDecimal('45')).toBe(45)
  })

  it('rejects non-numbers', () => {
    expect(parseDecimal('')).toBeNull()
    expect(parseDecimal('abc')).toBeNull()
    expect(parseDecimal('12,5x')).toBeNull()
  })
})

describe('locale formatting', () => {
  it('follows a Luxembourg locale', () => {
    useLanguage('fr-LU')
    expect(localCurrency()).toBe('EUR')
    expect(formatDecimalInput(13.5)).toBe('13,5')
    expect(formatPrice(45, 'EUR')).toMatch(/45,00\s€/)
    expect(tierSymbol('MEDIUM', 'GBP')).toBe('£££')
  })

  it('follows a US locale', () => {
    useLanguage('en-US')
    expect(localCurrency()).toBe('USD')
    expect(formatDecimalInput(13.5)).toBe('13.5')
    expect(formatPrice(45, 'USD')).toBe('$45.00')
  })
})
