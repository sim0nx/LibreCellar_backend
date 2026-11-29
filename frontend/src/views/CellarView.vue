<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'

import type { Wine } from '@/api/types'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import RackFormDialog from '@/components/RackFormDialog.vue'
import SharedBadge from '@/components/SharedBadge.vue'
import { useAuthStore } from '@/stores/auth'
import { useCellarStore } from '@/stores/cellar'
import { useNotifyStore } from '@/stores/notify'
import { formatDecimal } from '@/utils/format'
import { WINE_TYPE_COLORS } from '@/utils/labels'

const auth = useAuthStore()
const cellar = useCellarStore()
const notify = useNotifyStore()
const router = useRouter()

onMounted(() => cellar.ensureLoaded())

const defaultRackId = computed(() => auth.user?.default_location ?? null)
/** The racks, the default one first. */
const racks = computed(() => {
  const all = cellar.racks
  const first = all.find((r) => r.id === defaultRackId.value)
  return first ? [first, ...all.filter((r) => r !== first)] : all
})

// The rack picked stays selected; the default rack (else the first one) when none is or it is gone
const selectedId = ref<string | null>(null)
watch(
  racks,
  (list) => {
    if (!list.some((r) => r.id === selectedId.value)) selectedId.value = list[0]?.id ?? null
  },
  { immediate: true },
)
const rack = computed(() => (selectedId.value ? cellar.racksById.get(selectedId.value) : undefined))
const readOnly = computed(() => rack.value?.access === 'read')
const isDefaultRack = computed(() => !!rack.value && rack.value.id === defaultRackId.value)

async function toggleDefaultRack() {
  if (!rack.value) return
  const name = rack.value.name
  try {
    await auth.setDefaultLocation(isDefaultRack.value ? null : rack.value.id)
    notify.info(
      isDefaultRack.value
        ? `${name} is now the default rack`
        : `${name} is no longer the default rack`,
    )
  } catch (err) {
    notify.error(err, 'Changing the default rack failed')
  }
}

const winesInRack = computed(() => cellar.wines.filter((w) => w.location_id === rack.value?.id))
/** Wines per slot ("row:col"); a slot can hold several wines. */
const bySlot = computed(() => {
  const map = new Map<string, Wine[]>()
  for (const w of winesInRack.value) {
    if (w.slot_row == null || w.slot_column == null) continue
    const key = `${w.slot_row}:${w.slot_column}`
    map.set(key, [...(map.get(key) ?? []), w])
  }
  return map
})
const slotOf = (row: number, col: number) => bySlot.value.get(`${row}:${col}`) ?? []
const bottles = (wines: Wine[]) => wines.reduce((n, w) => n + w.quantity, 0)
const withoutSlot = computed(() =>
  winesInRack.value.filter((w) => w.slot_row == null || w.slot_column == null),
)
/** Bottles that may go into this rack: same collection, in stock, editable. */
const candidates = computed(() =>
  cellar.wines.filter(
    (w) =>
      w.quantity > 0 &&
      w.access !== 'read' &&
      (!rack.value?.owner || !w.owner || w.owner === rack.value.owner) &&
      !(w.location_id === rack.value?.id && w.slot_row != null),
  ),
)

const rackFormOpen = ref(false)
const editingRack = ref(false)
const deleteOpen = ref(false)
const busy = ref(false)

// Slot interaction: pick a wine for an empty slot, or act on an occupied one
const pickSlot = ref<{ row: number; col: number } | null>(null)
const pickSearch = ref('')
/** The occupied slot whose wines are shown */
const openedSlot = ref<{ row: number; col: number } | null>(null)
const openedWines = computed(() =>
  openedSlot.value ? slotOf(openedSlot.value.row, openedSlot.value.col) : [],
)
const moving = ref<Wine | null>(null)

const pickList = computed(() => {
  const q = pickSearch.value.trim().toLowerCase()
  return candidates.value.filter(
    (w) => !q || `${w.name} ${w.vintage} ${w.producer ?? ''}`.toLowerCase().includes(q),
  )
})

function openSlot(row: number, col: number) {
  if (moving.value && !readOnly.value) {
    place(moving.value, row, col)
    moving.value = null
    return
  }
  if (slotOf(row, col).length) {
    openedSlot.value = { row, col }
    return
  }
  if (!readOnly.value) openPicker(row, col)
}

function openPicker(row: number, col: number) {
  openedSlot.value = null
  pickSearch.value = ''
  pickSlot.value = { row, col }
}

async function place(w: Wine, row: number, col: number) {
  if (!rack.value) return
  if (await cellar.assignSlot(w.id, rack.value.id, row, col)) {
    notify.info(`Placed ${w.name} in row ${row + 1}, slot ${col + 1}`)
  }
}

function pickWine(w: Wine) {
  const slot = pickSlot.value
  pickSlot.value = null
  if (slot) place(w, slot.row, slot.col)
}

async function unassign(w: Wine) {
  if (openedWines.value.length <= 1) openedSlot.value = null
  if (await cellar.assignSlot(w.id, null, null, null)) notify.info(`Took ${w.name} out of the rack`)
}

function startMove(w: Wine) {
  openedSlot.value = null
  moving.value = w
}

function openRackForm(edit: boolean) {
  editingRack.value = edit
  rackFormOpen.value = true
}

async function removeRack() {
  if (!rack.value) return
  busy.value = true
  const name = rack.value.name
  const ok = await cellar.deleteRack(rack.value.id)
  busy.value = false
  deleteOpen.value = false
  if (ok) notify.info(`Deleted rack ${name}`)
}

const filled = computed(() => bySlot.value.size)
const bottlesInRack = computed(() => bottles(winesInRack.value))
</script>

<template>
  <v-container fluid class="pa-4">
    <div class="d-flex flex-wrap align-center ga-3 mb-3">
      <div>
        <div class="text-h5">Cellar</div>
        <div class="text-body-2 text-medium-emphasis">Racks and bottle positions</div>
      </div>
      <v-spacer />
      <v-btn color="primary" prepend-icon="mdi-plus" @click="openRackForm(false)">Add rack</v-btn>
    </div>

    <v-progress-linear v-if="cellar.loading && !cellar.loaded" indeterminate color="primary" />
    <v-empty-state
      v-else-if="!cellar.racks.length"
      icon="mdi-grid"
      title="No racks yet"
      text="Add a rack to place bottles in it"
    />

    <template v-else>
      <v-chip-group v-model="selectedId" mandatory selected-class="text-primary" class="mb-2">
        <v-chip v-for="r in racks" :key="r.id" :value="r.id" variant="outlined" filter>
          <v-icon icon="mdi-circle" :color="r.color_hex" size="x-small" class="mr-1" />
          {{ r.name }}
          <v-icon
            v-if="r.id === defaultRackId"
            icon="mdi-star"
            size="x-small"
            class="ml-1"
            aria-label="Default rack"
          />
          <SharedBadge :entry="r" icon-only class="ml-1" />
        </v-chip>
      </v-chip-group>

      <v-card v-if="rack" variant="outlined" class="mb-3">
        <v-card-item>
          <v-card-title>{{ rack.name }}</v-card-title>
          <v-card-subtitle>
            {{ rack.rows }} rows × {{ rack.columns }} slots · {{ filled }}/{{
              rack.rows * rack.columns
            }}
            filled · {{ bottlesInRack }} bottle{{ bottlesInRack === 1 ? '' : 's' }}
            <template v-if="rack.temperature_celsius != null">
              · {{ formatDecimal(rack.temperature_celsius) }} °C</template
            >
            <template v-if="rack.humidity_percent != null">
              · {{ formatDecimal(rack.humidity_percent) }} % RH</template
            >
          </v-card-subtitle>
          <template #append>
            <v-btn
              :icon="isDefaultRack ? 'mdi-star' : 'mdi-star-outline'"
              variant="text"
              :color="isDefaultRack ? 'primary' : undefined"
              :aria-label="
                isDefaultRack ? 'Default rack (tap to unset)' : 'Make this the default rack'
              "
              :title="
                isDefaultRack
                  ? 'Default rack: the cellar opens with it'
                  : 'Open the cellar with this rack'
              "
              @click="toggleDefaultRack"
            />
            <SharedBadge v-if="readOnly" :entry="rack" />
            <template v-else>
              <v-btn
                icon="mdi-pencil"
                variant="text"
                aria-label="Edit rack"
                @click="openRackForm(true)"
              />
              <v-btn
                icon="mdi-delete-outline"
                variant="text"
                color="error"
                aria-label="Delete rack"
                @click="deleteOpen = true"
              />
            </template>
          </template>
        </v-card-item>
        <v-card-text v-if="rack.description" class="pt-0">{{ rack.description }}</v-card-text>
      </v-card>

      <v-alert
        v-if="moving"
        type="info"
        variant="tonal"
        density="compact"
        class="mb-3"
        closable
        @click:close="moving = null"
      >
        Moving {{ moving.name }} ({{ moving.vintage }}): click a slot.
      </v-alert>

      <div v-if="rack" class="rack-scroll mb-4">
        <div
          class="rack-grid"
          :style="{ gridTemplateColumns: `2rem repeat(${rack.columns}, minmax(4.5rem, 1fr))` }"
        >
          <div />
          <div
            v-for="c in rack.columns"
            :key="`h${c}`"
            class="text-caption text-center text-medium-emphasis"
          >
            {{ c }}
          </div>
          <template v-for="r in rack.rows" :key="`r${r}`">
            <div class="text-caption text-medium-emphasis d-flex align-center justify-center">
              {{ r }}
            </div>
            <button
              v-for="c in rack.columns"
              :key="`${r}:${c}`"
              type="button"
              class="slot"
              :class="{
                occupied: slotOf(r - 1, c - 1).length,
                locked: readOnly && !slotOf(r - 1, c - 1).length,
              }"
              :style="
                slotOf(r - 1, c - 1).length
                  ? { borderColor: WINE_TYPE_COLORS[slotOf(r - 1, c - 1)[0]!.wine_type] }
                  : {}
              "
              :title="
                slotOf(r - 1, c - 1)
                  .map((w) => `${w.quantity} × ${w.name} (${w.vintage})`)
                  .join('\n') || `Row ${r}, slot ${c}`
              "
              @click="openSlot(r - 1, c - 1)"
            >
              <template v-if="slotOf(r - 1, c - 1).length">
                <span class="count">{{ bottles(slotOf(r - 1, c - 1)) }}</span>
                <template v-if="slotOf(r - 1, c - 1).length === 1">
                  <span class="font-weight-bold">{{ slotOf(r - 1, c - 1)[0]!.vintage }}</span>
                  <span class="text-truncate d-block">{{ slotOf(r - 1, c - 1)[0]!.name }}</span>
                </template>
                <template v-else>
                  <span
                    v-for="w in slotOf(r - 1, c - 1)"
                    :key="w.id"
                    class="text-truncate d-block wine-line"
                    :style="{ borderLeftColor: WINE_TYPE_COLORS[w.wine_type] }"
                    >{{ w.vintage }} {{ w.name }}</span
                  >
                </template>
              </template>
              <v-icon v-else-if="!readOnly" icon="mdi-plus" size="small" class="text-disabled" />
            </button>
          </template>
        </div>
      </div>

      <v-card v-if="withoutSlot.length" variant="tonal" title="In this rack without a slot">
        <v-list density="compact" class="bg-transparent">
          <v-list-item
            v-for="w in withoutSlot"
            :key="w.id"
            :title="`${w.name} (${w.vintage})`"
            :to="`/wines/${w.id}`"
          >
            <template v-if="!readOnly" #append>
              <v-btn size="small" variant="text" @click.prevent="startMove(w)">Place</v-btn>
            </template>
          </v-list-item>
        </v-list>
      </v-card>
    </template>

    <!-- Pick a bottle for an empty slot -->
    <v-dialog
      :model-value="!!pickSlot"
      max-width="520"
      scrollable
      @update:model-value="pickSlot = null"
    >
      <v-card v-if="pickSlot" :title="`Row ${pickSlot.row + 1}, slot ${pickSlot.col + 1}`">
        <v-card-text>
          <v-text-field
            v-model="pickSearch"
            prepend-inner-icon="mdi-magnify"
            label="Search bottles"
            hide-details
            class="mb-2"
            autofocus
          />
          <v-list v-if="pickList.length" density="compact">
            <v-list-item
              v-for="w in pickList"
              :key="w.id"
              :title="`${w.name} (${w.vintage})`"
              :subtitle="
                w.location_id ? 'Moves it from its current place' : `${w.quantity} in stock`
              "
              @click="pickWine(w)"
            />
          </v-list>
          <div v-else class="text-medium-emphasis pa-2">No bottles available for this rack.</div>
        </v-card-text>
        <v-card-actions><v-spacer /><v-btn @click="pickSlot = null">Cancel</v-btn></v-card-actions>
      </v-card>
    </v-dialog>

    <!-- Occupied slot -->
    <v-dialog
      :model-value="!!openedSlot"
      max-width="520"
      scrollable
      @update:model-value="openedSlot = null"
    >
      <v-card
        v-if="openedSlot"
        :title="`Row ${openedSlot.row + 1}, slot ${openedSlot.col + 1}`"
        :subtitle="`${bottles(openedWines)} bottle${bottles(openedWines) === 1 ? '' : 's'}`"
      >
        <v-card-text>
          <v-list density="compact" class="py-0">
            <v-list-item
              v-for="w in openedWines"
              :key="w.id"
              :title="`${w.name} (${w.vintage})`"
              :subtitle="
                [`${w.quantity} in stock`, w.producer, w.varietal].filter(Boolean).join(' · ')
              "
              class="px-0"
            >
              <template #prepend>
                <v-icon icon="mdi-bottle-wine" :color="WINE_TYPE_COLORS[w.wine_type]" />
              </template>
              <template #append>
                <SharedBadge :entry="w" icon-only class="mr-1" />
                <v-btn
                  icon="mdi-information-outline"
                  size="small"
                  variant="text"
                  aria-label="Details"
                  @click="router.push(`/wines/${w.id}`)"
                />
                <template v-if="!readOnly && w.access !== 'read'">
                  <v-btn
                    icon="mdi-cursor-move"
                    size="small"
                    variant="text"
                    aria-label="Move"
                    @click="startMove(w)"
                  />
                  <v-btn
                    icon="mdi-tray-remove"
                    size="small"
                    variant="text"
                    color="error"
                    aria-label="Remove from slot"
                    @click="unassign(w)"
                  />
                </template>
              </template>
            </v-list-item>
          </v-list>
        </v-card-text>
        <v-card-actions>
          <v-btn
            v-if="!readOnly"
            prepend-icon="mdi-plus"
            @click="openPicker(openedSlot.row, openedSlot.col)"
            >Add a wine here</v-btn
          >
          <v-spacer />
          <v-btn @click="openedSlot = null">Close</v-btn>
        </v-card-actions>
      </v-card>
    </v-dialog>

    <RackFormDialog
      v-model="rackFormOpen"
      :rack="editingRack ? rack : null"
      @saved="(id) => (selectedId = id)"
    />
    <ConfirmDialog
      v-model="deleteOpen"
      title="Delete rack?"
      :text="`'${rack?.name}' will be deleted; its bottles stay in the collection without a place.`"
      :busy="busy"
      @confirm="removeRack"
    />
  </v-container>
</template>

<style scoped>
.rack-scroll {
  overflow-x: auto;
}
.rack-grid {
  display: grid;
  gap: 6px;
  min-width: min-content;
}
.slot {
  position: relative;
  min-height: 3.5rem;
  padding: 4px;
  border: 1px dashed rgba(var(--v-border-color), var(--v-border-opacity));
  border-radius: 8px;
  background: rgb(var(--v-theme-surface));
  color: inherit;
  font-size: 0.72rem;
  line-height: 1.2;
  text-align: center;
  overflow: hidden;
  cursor: pointer;
}
.slot.occupied {
  border-style: solid;
  border-width: 2px;
  background: rgba(var(--v-theme-primary), 0.08);
}
.count {
  position: absolute;
  top: 2px;
  right: 3px;
  min-width: 1.1rem;
  padding: 0 3px;
  border-radius: 8px;
  background: rgb(var(--v-theme-primary));
  color: rgb(var(--v-theme-on-primary));
  font-size: 0.65rem;
  font-weight: bold;
}
.wine-line {
  padding-left: 3px;
  border-left: 3px solid;
  text-align: left;
}
.slot.locked {
  cursor: default;
}
.slot:focus-visible {
  outline: 2px solid rgb(var(--v-theme-primary));
}
</style>
