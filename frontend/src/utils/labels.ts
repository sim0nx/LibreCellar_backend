import type { PriceTier, WineType } from '@/api/types'
import { currencySymbol } from './format'

export const WINE_TYPE_LABELS: Record<WineType, string> = {
  RED: 'Red',
  WHITE: 'White',
  ROSE: 'Rosé',
  SPARKLING: 'Sparkling',
  DESSERT: 'Dessert',
  FORTIFIED: 'Fortified',
}

export const WINE_TYPE_COLORS: Record<WineType, string> = {
  RED: '#88253B',
  WHITE: '#C9B458',
  ROSE: '#E27B88',
  SPARKLING: '#B8962E',
  DESSERT: '#C68B25',
  FORTIFIED: '#5D4037',
}

export const PRICE_TIER_INFO: Record<PriceTier, { label: string; level: number; color: string }> = {
  CHEAP: { label: 'Cheap', level: 1, color: '#68875B' },
  NORMAL: { label: 'Normal', level: 2, color: '#4A7C59' },
  MEDIUM: { label: 'Medium', level: 3, color: '#C68B25' },
  EXPENSIVE: { label: 'Expensive', level: 4, color: '#C75D4D' },
  VERY_EXPENSIVE: { label: 'Very expensive', level: 5, color: '#88253B' },
}

/** Tier marking in the wine's currency, e.g. "€€€". */
export function tierSymbol(tier: PriceTier, currency?: string | null): string {
  const symbol = currencySymbol(currency)
  const level = PRICE_TIER_INFO[tier].level
  return symbol.length === 1 ? symbol.repeat(level) : `${symbol}×${level}`
}
