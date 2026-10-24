<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import type { Wine } from '@/api/types'
import StatBarChart from '@/components/StatBarChart.vue'
import { useCellarStore } from '@/stores/cellar'
import { findCountry } from '@/utils/countries'
import { formatPrice, formatWholePrice, localCurrency } from '@/utils/format'

const cellar = useCellarStore()
const router = useRouter()

onMounted(() => cellar.ensureLoaded())

/** Per chart: also count wines without bottles left */
const includeEmpty = ref({ countries: false, prices: false, vintages: false })
const winesFor = (all: boolean) => cellar.wines.filter((w) => all || w.quantity > 0)

const plural = (n: number, word: string, many = `${word}s`) => `${n} ${n === 1 ? word : many}`
const bottles = (wines: Wine[]) => wines.reduce((n, w) => n + Math.max(0, w.quantity), 0)
const tip = (title: string, wines: Wine[]) =>
  `<div style="font-weight:600;margin-bottom:2px">${title}</div>` +
  `${plural(wines.length, 'wine')} · ${plural(bottles(wines), 'bottle')}`

// --- Headline figures (wines with bottles left) ---
const inStock = computed(() => winesFor(false))
const tiles = computed(() => {
  const w = inStock.value
  const years = w.map((x) => x.vintage)
  const countries = new Set(w.map((x) => countryOf(x)?.name).filter(Boolean))
  return [
    { label: 'Wines in stock', value: String(w.length), icon: 'mdi-glass-wine' },
    { label: 'Bottles', value: String(bottles(w)), icon: 'mdi-bottle-wine' },
    { label: 'Countries', value: String(countries.size), icon: 'mdi-earth' },
    {
      label: 'Vintages',
      value: years.length ? `${Math.min(...years)}–${Math.max(...years)}` : '–',
      icon: 'mdi-calendar-range',
    },
  ]
})

// --- Wines per country ---
const countryOf = (w: Wine) => (w.country ? findCountry(w.country) : undefined)
const byCountry = computed(() => {
  const groups = new Map<string, { name: string; flag: string; wines: Wine[] }>()
  let unknown = 0
  for (const w of winesFor(includeEmpty.value.countries)) {
    if (!w.country?.trim()) {
      unknown++
      continue
    }
    const c = countryOf(w)
    const name = c?.name ?? w.country.trim()
    const group = groups.get(name) ?? { name, flag: c?.flag ?? '🌐', wines: [] }
    group.wines.push(w)
    groups.set(name, group)
  }
  const rows = [...groups.values()].sort(
    (a, b) => b.wines.length - a.wines.length || a.name.localeCompare(b.name),
  )
  return { rows, unknown }
})

function openCountry(index: number) {
  const row = byCountry.value.rows[index]
  if (!row) return
  router.push({
    path: '/wines',
    query: { country: row.name, ...(includeEmpty.value.countries ? { depleted: '1' } : {}) },
  })
}

// --- Price per bottle ---
const PRICE_EDGES = [0, 5, 10, 15, 20, 30, 50, 75, 100, 150, 250]
const priced = computed(() =>
  winesFor(includeEmpty.value.prices).filter((w) => w.purchase_price != null),
)
/** Prices are only comparable within one currency; the most used one is shown first */
const currencies = computed(() => {
  const counts = new Map<string, number>()
  for (const w of priced.value) {
    const cur = w.currency || localCurrency()
    counts.set(cur, (counts.get(cur) ?? 0) + 1)
  }
  return [...counts.entries()].sort((a, b) => b[1] - a[1]).map(([code]) => code)
})
const currency = ref<string | null>(null)
watch(
  currencies,
  (list) => {
    if (!currency.value || !list.includes(currency.value)) currency.value = list[0] ?? null
  },
  { immediate: true },
)
const priceBuckets = computed(() => {
  const cur = currency.value
  const wines = priced.value.filter((w) => (w.currency || localCurrency()) === cur)
  const buckets = PRICE_EDGES.map((from, i) => ({
    from,
    to: PRICE_EDGES[i + 1] ?? null,
    wines: [] as Wine[],
  }))
  for (const w of wines) {
    const price = w.purchase_price!
    const i = PRICE_EDGES.filter((edge) => price >= edge).length - 1
    buckets[Math.max(0, i)]!.wines.push(w)
  }
  // Up to the most expensive one; at least up to 30 so a cheap cellar still has a scale
  const used = buckets.map((b, i) => (b.wines.length ? i : -1))
  const last = Math.max(...used, PRICE_EDGES.indexOf(20))
  const sorted = wines.map((w) => w.purchase_price!).sort((a, b) => a - b)
  const median = sorted.length ? sorted[Math.floor((sorted.length - 1) / 2)]! : null
  return { buckets: buckets.slice(0, last + 1), count: wines.length, median }
})
const priceLabel = (b: { from: number; to: number | null }) =>
  b.to == null
    ? `${formatWholePrice(b.from, currency.value)}+`
    : `${formatWholePrice(b.from, currency.value)}–${formatWholePrice(b.to, currency.value)}`
const unpriced = computed(
  () => winesFor(includeEmpty.value.prices).filter((w) => w.purchase_price == null).length,
)

// --- Vintages ---
const byVintage = computed(() => {
  const wines = winesFor(includeEmpty.value.vintages)
  if (!wines.length) return []
  const years = wines.map((w) => w.vintage)
  const min = Math.min(...years)
  const max = Math.max(...years)
  // Every year in the range, so gaps show as gaps
  return Array.from({ length: max - min + 1 }, (_, i) => ({
    year: min + i,
    wines: wines.filter((w) => w.vintage === min + i),
  }))
})

function openVintage(index: number) {
  const row = byVintage.value[index]
  if (!row?.wines.length) return
  router.push({
    path: '/wines',
    query: { vintage: String(row.year), ...(includeEmpty.value.vintages ? { depleted: '1' } : {}) },
  })
}
</script>

<template>
  <v-container fluid class="pa-4">
    <div class="mb-4">
      <div class="text-h5">Statistics</div>
      <div class="text-body-2 text-medium-emphasis">
        Your collection at a glance · click a country or vintage to see its wines
      </div>
    </div>

    <v-progress-linear v-if="cellar.loading && !cellar.loaded" indeterminate color="primary" />
    <v-empty-state
      v-else-if="!cellar.wines.length"
      icon="mdi-chart-bar"
      title="No wines yet"
      text="Statistics appear once you add wines"
    />

    <template v-else>
      <v-row dense class="mb-2">
        <v-col v-for="t in tiles" :key="t.label" cols="6" md="3">
          <v-card class="tile pa-4" variant="flat">
            <div class="d-flex align-center ga-2 text-medium-emphasis text-body-2">
              <v-icon :icon="t.icon" size="small" color="primary" />
              {{ t.label }}
            </div>
            <div class="tile-value">{{ t.value }}</div>
          </v-card>
        </v-col>
      </v-row>

      <v-row>
        <v-col cols="12" lg="6">
          <v-card class="chart-card" variant="flat">
            <v-card-item>
              <v-card-title>Wines per country</v-card-title>
              <v-card-subtitle>
                {{ plural(byCountry.rows.length, 'country', 'countries') }}
                <template v-if="byCountry.unknown">
                  · {{ byCountry.unknown }} without a country</template
                >
              </v-card-subtitle>
              <template #append>
                <v-switch
                  v-model="includeEmpty.countries"
                  label="Include empty"
                  color="primary"
                  density="compact"
                  hide-details
                  inset
                />
              </template>
            </v-card-item>
            <v-card-text>
              <StatBarChart
                v-if="byCountry.rows.length"
                horizontal
                clickable
                :labels="byCountry.rows.map((r) => `${r.flag}  ${r.name}`)"
                :values="byCountry.rows.map((r) => r.wines.length)"
                :tooltip="
                  (i) =>
                    tip(
                      `${byCountry.rows[i]!.flag} ${byCountry.rows[i]!.name}`,
                      byCountry.rows[i]!.wines,
                    ) +
                    '<div style=\'opacity:.6;font-size:12px;margin-top:4px\'>Click to show these wines</div>'
                "
                :height="Math.max(160, byCountry.rows.length * 34 + 16)"
                @select="openCountry"
              />
              <div v-else class="empty">No wines with a country</div>
            </v-card-text>
          </v-card>
        </v-col>

        <v-col cols="12" lg="6">
          <v-card class="chart-card" variant="flat">
            <v-card-item>
              <v-card-title>Price per bottle</v-card-title>
              <v-card-subtitle>
                {{ plural(priceBuckets.count, 'wine') }}
                <template v-if="priceBuckets.median != null">
                  · median {{ formatPrice(priceBuckets.median, currency) }}</template
                >
                <template v-if="unpriced"> · {{ unpriced }} without a price</template>
              </v-card-subtitle>
              <template #append>
                <v-switch
                  v-model="includeEmpty.prices"
                  label="Include empty"
                  color="primary"
                  density="compact"
                  hide-details
                  inset
                />
              </template>
            </v-card-item>
            <v-card-text>
              <v-chip-group
                v-if="currencies.length > 1"
                v-model="currency"
                mandatory
                selected-class="bg-primary"
                class="mt-n2"
              >
                <v-chip v-for="c in currencies" :key="c" :value="c" size="small" variant="outlined">
                  {{ c }}
                </v-chip>
              </v-chip-group>
              <StatBarChart
                v-if="priceBuckets.count"
                :labels="priceBuckets.buckets.map(priceLabel)"
                :values="priceBuckets.buckets.map((b) => b.wines.length)"
                :tooltip="
                  (i) => tip(priceLabel(priceBuckets.buckets[i]!), priceBuckets.buckets[i]!.wines)
                "
                :height="320"
              />
              <div v-else class="empty">No wines with a price</div>
            </v-card-text>
          </v-card>
        </v-col>

        <v-col cols="12">
          <v-card class="chart-card" variant="flat">
            <v-card-item>
              <v-card-title>Vintages</v-card-title>
              <v-card-subtitle>
                {{ plural(byVintage.filter((v) => v.wines.length).length, 'vintage') }}
              </v-card-subtitle>
              <template #append>
                <v-switch
                  v-model="includeEmpty.vintages"
                  label="Include empty"
                  color="primary"
                  density="compact"
                  hide-details
                  inset
                />
              </template>
            </v-card-item>
            <v-card-text>
              <StatBarChart
                v-if="byVintage.length"
                clickable
                :labels="byVintage.map((v) => String(v.year))"
                :values="byVintage.map((v) => v.wines.length)"
                :tooltip="
                  (i) =>
                    tip(String(byVintage[i]!.year), byVintage[i]!.wines) +
                    (byVintage[i]!.wines.length
                      ? '<div style=\'opacity:.6;font-size:12px;margin-top:4px\'>Click to show these wines</div>'
                      : '')
                "
                :height="300"
                @select="openVintage"
              />
              <div v-else class="empty">No wines</div>
            </v-card-text>
          </v-card>
        </v-col>
      </v-row>
    </template>
  </v-container>
</template>

<style scoped>
.tile,
.chart-card {
  border: 1px solid rgba(var(--v-border-color), 0.08);
  background:
    linear-gradient(135deg, rgba(var(--v-theme-primary), 0.07), transparent 60%),
    rgb(var(--v-theme-surface));
  box-shadow:
    0 1px 2px rgba(0, 0, 0, 0.04),
    0 8px 24px rgba(0, 0, 0, 0.04);
}
.chart-card {
  height: 100%;
  background: rgb(var(--v-theme-surface));
}
.tile-value {
  white-space: nowrap;
  margin-top: 4px;
  font-size: clamp(1.4rem, 2.4vw, 1.9rem);
  font-weight: 600;
  line-height: 1.2;
  letter-spacing: -0.02em;
  font-variant-numeric: tabular-nums;
}
.empty {
  padding: 48px 0;
  text-align: center;
  color: rgba(var(--v-theme-on-surface), 0.5);
}
</style>
