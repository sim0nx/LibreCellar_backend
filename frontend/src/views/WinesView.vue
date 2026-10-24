<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import type { Wine, WineType } from '@/api/types'
import { WINE_TYPES } from '@/api/types'
import SharedBadge from '@/components/SharedBadge.vue'
import WineFormDialog from '@/components/WineFormDialog.vue'
import WinePicture from '@/components/WinePicture.vue'
import { splitGrapes, useCellarStore } from '@/stores/cellar'
import { useNotifyStore } from '@/stores/notify'
import { findCountry } from '@/utils/countries'
import { formatPrice } from '@/utils/format'
import { PRICE_TIER_INFO, tierSymbol, WINE_TYPE_LABELS } from '@/utils/labels'

const cellar = useCellarStore()
const notify = useNotifyStore()
const route = useRoute()
const router = useRouter()

onMounted(() => cellar.ensureLoaded())

// View preferences are remembered in this browser
const PREFS_KEY = 'librecellar.wineList'
interface Prefs {
  view: 'cards' | 'table'
  showDepleted: boolean
  hideReadOnlyShared: boolean
  hideWritableShared: boolean
  sort: 'vintage' | 'name' | 'quantity' | 'rating' | 'price'
  descending: boolean
}
function loadPrefs(): Prefs {
  const defaults: Prefs = {
    view: 'cards',
    showDepleted: false,
    hideReadOnlyShared: false,
    hideWritableShared: false,
    sort: 'vintage',
    descending: true,
  }
  try {
    return { ...defaults, ...JSON.parse(localStorage.getItem(PREFS_KEY) ?? '{}') }
  } catch {
    return defaults
  }
}
const prefs = ref<Prefs>(loadPrefs())
watch(
  prefs,
  (p) => {
    try {
      localStorage.setItem(PREFS_KEY, JSON.stringify(p))
    } catch {
      // storage unavailable: preferences last for this page only
    }
  },
  { deep: true },
)

// Filters linked from the statistics page: ?country=France&vintage=2015,2016&depleted=1
const queryList = (v: unknown) =>
  (Array.isArray(v) ? v : [v]).flatMap((x) => (typeof x === 'string' ? x.split(',') : []))
const countryFilter = computed(() => queryList(route.query.country).filter(Boolean))
const vintageFilter = computed(() =>
  queryList(route.query.vintage)
    .map(Number)
    .filter((y) => Number.isInteger(y)),
)
watch(
  () => route.query.depleted,
  (d) => {
    if (d === '1') prefs.value.showDepleted = true
  },
  { immediate: true },
)
function clearQueryFilter(key: 'country' | 'vintage') {
  const query = { ...route.query }
  delete query[key]
  delete query.depleted
  router.replace({ query })
}
/** Same country, however the wine spells it (name, code or alias) */
const countryKey = (c: string | null | undefined) =>
  (findCountry(c)?.name ?? c ?? '').trim().toLowerCase()
const flagOf = (w: Wine) => (w.country ? (findCountry(w.country)?.flag ?? '') : '')
function placeLine(w: Wine, withRegion: boolean): string {
  const country = w.country ? `${flagOf(w)} ${w.country}`.trim() : null
  return [w.producer, country, withRegion ? w.region : null].filter(Boolean).join(' · ')
}

const search = ref('')
const types = ref<WineType[]>([])
const formOpen = ref(false)

const sortItems = [
  { title: 'Vintage', value: 'vintage' },
  { title: 'Name', value: 'name' },
  { title: 'Bottles', value: 'quantity' },
  { title: 'Rating', value: 'rating' },
  { title: 'Price', value: 'price' },
]

const filtered = computed(() => {
  const q = search.value.trim().toLowerCase()
  const p = prefs.value
  const list = cellar.wines.filter((w) => {
    if (!p.showDepleted && w.quantity <= 0) return false
    if (p.hideReadOnlyShared && w.access === 'read') return false
    if (p.hideWritableShared && w.access === 'write') return false
    if (types.value.length && !types.value.includes(w.wine_type)) return false
    if (
      countryFilter.value.length &&
      !countryFilter.value.some((c) => countryKey(c) === countryKey(w.country))
    )
      return false
    if (vintageFilter.value.length && !vintageFilter.value.includes(w.vintage)) return false
    if (!q) return true
    return [w.name, String(w.vintage), w.producer, w.varietal, w.country, w.region, w.barcode]
      .filter(Boolean)
      .some((field) => field!.toLowerCase().includes(q))
  })
  const key = (w: Wine): number | string => {
    switch (p.sort) {
      case 'name':
        return w.name.toLowerCase()
      case 'quantity':
        return w.quantity
      case 'rating':
        return w.tasting_rating ?? 0
      case 'price':
        return w.purchase_price ?? 0
      default:
        return w.vintage
    }
  }
  return [...list].sort((a, b) => {
    const ka = key(a)
    const kb = key(b)
    const cmp = typeof ka === 'string' ? ka.localeCompare(kb as string) : ka - (kb as number)
    return p.descending ? -cmp : cmp
  })
})

const totals = computed(() => {
  const inStock = cellar.wines.reduce((sum, w) => sum + Math.max(0, w.quantity), 0)
  const placed = cellar.wines
    .filter((w) => w.location_id && w.quantity > 0)
    .reduce((s, w) => s + w.quantity, 0)
  return { inStock, placed, depleted: cellar.wines.filter((w) => w.quantity <= 0).length }
})
const sharedFilterActive = computed(
  () => prefs.value.hideReadOnlyShared || prefs.value.hideWritableShared,
)

function rackLabel(w: Wine): string {
  const rack = w.location_id ? cellar.racksById.get(w.location_id) : undefined
  if (!rack) return 'Unassigned'
  return w.slot_label ? `${rack.name} · ${w.slot_label}` : rack.name
}

async function tickOff(w: Wine) {
  if (await cellar.tickOff(w.id)) notify.info(`Ticked off a bottle of ${w.name}`)
}

const tableHeaders = [
  { title: '', key: 'picture', sortable: false, width: 56 },
  { title: 'Wine', key: 'name' },
  { title: 'Vintage', key: 'vintage' },
  { title: 'Location', key: 'location', sortable: false },
  { title: 'Price', key: 'purchase_price' },
  { title: 'Bottles', key: 'quantity', align: 'end' as const },
  { title: '', key: 'actions', sortable: false, align: 'end' as const },
]
</script>

<template>
  <v-container fluid class="pa-4">
    <div class="d-flex flex-wrap align-center ga-3 mb-3">
      <div>
        <div class="text-h5">Wine collection</div>
        <div class="text-body-2 text-medium-emphasis">
          {{ totals.inStock }} in stock · {{ totals.placed }} placed
          <template v-if="totals.depleted">· {{ totals.depleted }} depleted</template>
        </div>
      </div>
      <v-spacer />
      <v-btn color="primary" prepend-icon="mdi-plus" @click="formOpen = true">Add wine</v-btn>
    </div>

    <v-row dense class="mb-1">
      <v-col cols="12" md="5">
        <v-text-field
          v-model="search"
          prepend-inner-icon="mdi-magnify"
          label="Search name, vintage, grape, barcode…"
          clearable
          hide-details
        />
      </v-col>
      <v-col cols="7" md="3">
        <v-select v-model="prefs.sort" :items="sortItems" label="Sort by" hide-details>
          <template #append>
            <v-btn
              :icon="prefs.descending ? 'mdi-sort-descending' : 'mdi-sort-ascending'"
              variant="text"
              aria-label="Toggle sort order"
              @click="prefs.descending = !prefs.descending"
            />
          </template>
        </v-select>
      </v-col>
      <v-col cols="5" md="4" class="d-flex align-center justify-end ga-1">
        <v-menu
          v-if="cellar.hasSharedEntries || sharedFilterActive"
          :close-on-content-click="false"
        >
          <template #activator="{ props }">
            <v-btn
              v-bind="props"
              :color="sharedFilterActive ? 'primary' : undefined"
              :variant="sharedFilterActive ? 'tonal' : 'text'"
              icon="mdi-filter-variant"
              aria-label="Filter shared wines"
            />
          </template>
          <v-list density="compact">
            <v-list-item>
              <v-checkbox
                v-model="prefs.hideReadOnlyShared"
                label="Hide read-only shared"
                hide-details
                density="compact"
              />
            </v-list-item>
            <v-list-item>
              <v-checkbox
                v-model="prefs.hideWritableShared"
                label="Hide read-write shared"
                hide-details
                density="compact"
              />
            </v-list-item>
          </v-list>
        </v-menu>
        <v-btn
          :icon="prefs.showDepleted ? 'mdi-eye' : 'mdi-eye-off'"
          :title="prefs.showDepleted ? 'Showing depleted wines' : 'Hiding depleted wines'"
          variant="text"
          @click="prefs.showDepleted = !prefs.showDepleted"
        />
        <v-btn-toggle
          v-model="prefs.view"
          mandatory
          density="comfortable"
          variant="outlined"
          divided
        >
          <v-btn value="cards" icon="mdi-view-grid-outline" aria-label="Cards" />
          <v-btn value="table" icon="mdi-table" aria-label="Table" />
        </v-btn-toggle>
      </v-col>
    </v-row>

    <div class="d-flex flex-wrap align-center ga-2 mb-2">
      <v-chip-group v-model="types" multiple column>
        <v-chip v-for="t in WINE_TYPES" :key="t" :value="t" filter variant="outlined">{{
          WINE_TYPE_LABELS[t]
        }}</v-chip>
      </v-chip-group>
      <v-chip
        v-if="countryFilter.length"
        color="primary"
        variant="flat"
        closable
        prepend-icon="mdi-earth"
        @click:close="clearQueryFilter('country')"
      >
        {{ countryFilter.map((c) => `${findCountry(c)?.flag ?? ''} ${c}`.trim()).join(', ') }}
      </v-chip>
      <v-chip
        v-if="vintageFilter.length"
        color="primary"
        variant="flat"
        closable
        prepend-icon="mdi-calendar"
        @click:close="clearQueryFilter('vintage')"
      >
        Vintage {{ vintageFilter.join(', ') }}
      </v-chip>
    </div>

    <v-progress-linear v-if="cellar.loading && !cellar.loaded" indeterminate color="primary" />

    <v-empty-state
      v-else-if="!filtered.length"
      icon="mdi-glass-wine"
      :title="cellar.wines.length ? 'No matching wines' : 'No wines yet'"
      :text="cellar.wines.length ? 'Change the search or filters' : 'Add your first bottle'"
    />

    <v-row v-else-if="prefs.view === 'cards'" dense>
      <v-col v-for="w in filtered" :key="w.id" cols="12" sm="6" md="4" lg="3" xl="2">
        <v-card
          :to="`/wines/${w.id}`"
          :class="{ 'opacity-60': w.quantity <= 0 }"
          height="100%"
          class="d-flex flex-column"
        >
          <WinePicture
            :photo-url="w.photo_url"
            :wine-type="w.wine_type"
            :height="120"
            class="ma-2 mb-0"
          />
          <v-card-item class="pb-1">
            <div class="d-flex align-center ga-2 mb-1">
              <v-chip size="x-small" color="primary" variant="flat" label>{{ w.vintage }}</v-chip>
              <v-spacer />
              <span
                :class="w.quantity > 0 ? 'text-secondary' : 'text-error'"
                class="text-caption font-weight-bold"
              >
                {{ w.quantity > 0 ? `${w.quantity} left` : 'Out of stock' }}
              </span>
            </div>
            <v-card-title class="text-subtitle-1 font-weight-bold pa-0">{{ w.name }}</v-card-title>
            <v-card-subtitle class="pa-0">
              {{ placeLine(w, true) || WINE_TYPE_LABELS[w.wine_type] }}
            </v-card-subtitle>
            <SharedBadge :entry="w" />
          </v-card-item>
          <v-card-text class="pt-1 pb-2 flex-grow-1">
            <div class="d-flex flex-wrap ga-1 mb-1">
              <v-chip
                v-for="g in splitGrapes(w.varietal).slice(0, 2)"
                :key="g"
                size="x-small"
                variant="tonal"
                >{{ g }}</v-chip
              >
            </div>
            <div class="d-flex align-center">
              <v-rating
                v-if="w.tasting_rating"
                :model-value="w.tasting_rating"
                readonly
                size="x-small"
                density="compact"
                color="secondary"
              />
              <v-spacer />
              <span
                class="text-caption font-weight-bold"
                :style="{ color: PRICE_TIER_INFO[w.price_tier].color }"
              >
                {{ tierSymbol(w.price_tier, w.currency) }}
              </span>
            </div>
            <div class="text-caption text-medium-emphasis text-truncate">
              <v-icon icon="mdi-map-marker-outline" size="x-small" /> {{ rackLabel(w) }}
            </div>
          </v-card-text>
          <v-card-actions class="pt-0">
            <v-btn
              block
              variant="tonal"
              size="small"
              prepend-icon="mdi-glass-wine"
              :disabled="w.quantity <= 0 || w.access === 'read'"
              @click.prevent.stop="tickOff(w)"
            >
              {{ w.quantity > 0 ? 'Tick off (−1)' : 'Depleted' }}
            </v-btn>
          </v-card-actions>
        </v-card>
      </v-col>
    </v-row>

    <v-data-table
      v-else
      :headers="tableHeaders"
      :items="filtered"
      item-value="id"
      density="comfortable"
      hover
      :items-per-page="50"
      @click:row="(_e: unknown, { item }: { item: Wine }) => router.push(`/wines/${item.id}`)"
    >
      <template #[`item.picture`]="{ item }">
        <WinePicture
          :photo-url="item.photo_url"
          :wine-type="item.wine_type"
          :height="40"
          :icon-size="22"
          class="my-1"
        />
      </template>
      <template #[`item.name`]="{ item }">
        <div class="font-weight-medium">
          {{ item.name }} <SharedBadge :entry="item" icon-only />
        </div>
        <div class="text-caption text-medium-emphasis">
          {{ placeLine(item, false) }}
        </div>
      </template>
      <template #[`item.location`]="{ item }">{{ rackLabel(item) }}</template>
      <template #[`item.purchase_price`]="{ item }">
        <span v-if="item.purchase_price != null">{{
          formatPrice(item.purchase_price, item.currency)
        }}</span>
      </template>
      <template #[`item.quantity`]="{ item }">
        <span :class="{ 'text-error': item.quantity <= 0 }">{{ item.quantity }}</span>
      </template>
      <template #[`item.actions`]="{ item }">
        <v-btn
          icon="mdi-minus"
          size="small"
          variant="text"
          aria-label="Tick off a bottle"
          :disabled="item.quantity <= 0 || item.access === 'read'"
          @click.stop="tickOff(item)"
        />
      </template>
    </v-data-table>

    <WineFormDialog v-model="formOpen" />
  </v-container>
</template>
