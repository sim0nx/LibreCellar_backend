<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import type { Grape, GrapeColor } from '@/api/types'
import ConfirmDialog from '@/components/ConfirmDialog.vue'
import { splitGrapes, useCellarStore } from '@/stores/cellar'
import { useNotifyStore } from '@/stores/notify'
import { WINE_TYPE_COLORS } from '@/utils/labels'

const cellar = useCellarStore()
const notify = useNotifyStore()

onMounted(() => cellar.ensureLoaded())

const busy = ref(false)
const resetOpen = ref(false)
const newName = ref<Record<GrapeColor, string>>({ RED: '', WHITE: '' })

const columns: { color: GrapeColor; title: string }[] = [
  { color: 'RED', title: 'Red grapes' },
  { color: 'WHITE', title: 'White grapes' },
]

const byColor = (color: GrapeColor) =>
  cellar.grapes.filter((g) => g.color === color).sort((a, b) => a.name.localeCompare(b.name))

/** Wines naming each grape (lowercase), also wines without bottles left; these cannot be removed */
const usage = computed(() => {
  const counts = new Map<string, number>()
  for (const w of cellar.wines)
    for (const g of new Set(splitGrapes(w.varietal).map((x) => x.toLowerCase())))
      counts.set(g, (counts.get(g) ?? 0) + 1)
  return counts
})
const usedBy = (g: Grape) => usage.value.get(g.name.toLowerCase()) ?? 0
const chipTitle = (g: Grape) => {
  const n = usedBy(g)
  const other = g.color === 'RED' ? 'white' : 'red'
  return n
    ? `Used by ${n} wine${n === 1 ? '' : 's'}, so it cannot be removed. Click to make it a ${other} grape`
    : `Click to make it a ${other} grape`
}

const listed = computed(() => new Set(cellar.grapes.map((g) => g.name.toLowerCase())))
/** Grapes entered on wines that are missing from the list */
const unlisted = computed(() =>
  cellar.knownGrapes.filter((g) => !listed.value.has(g.toLowerCase())),
)

async function save(list: Grape[], message: string) {
  busy.value = true
  const ok = await cellar.saveGrapes(list)
  busy.value = false
  if (ok) notify.info(message)
  return ok
}

async function add(color: GrapeColor, raw: string) {
  const name = raw.trim()
  if (!name) return
  if (listed.value.has(name.toLowerCase())) {
    notify.info(`${name} is already listed`)
    return
  }
  if (await save([...cellar.grapes, { name, color }], `Added ${name}`)) newName.value[color] = ''
}

function remove(grape: Grape) {
  save(
    cellar.grapes.filter((g) => g.name !== grape.name),
    `Removed ${grape.name}`,
  )
}

function switchColor(grape: Grape) {
  const color: GrapeColor = grape.color === 'RED' ? 'WHITE' : 'RED'
  save(
    cellar.grapes.map((g) => (g.name === grape.name ? { ...g, color } : g)),
    `${grape.name} is now a ${color === 'RED' ? 'red' : 'white'} grape`,
  )
}

async function reset() {
  busy.value = true
  const ok = await cellar.resetGrapes()
  busy.value = false
  resetOpen.value = false
  if (ok) notify.info('Grape list reset to the defaults')
}
</script>

<template>
  <v-container fluid class="pa-4">
    <div class="d-flex flex-wrap align-center ga-3 mb-3">
      <div>
        <div class="text-h5">Grapes</div>
        <div class="text-body-2 text-medium-emphasis">
          Varieties suggested when entering a wine, red ones first for red and rosé wines. Grapes
          used by wines (number shown) cannot be removed.
        </div>
      </div>
      <v-spacer />
      <v-btn variant="outlined" prepend-icon="mdi-restore" @click="resetOpen = true"
        >Reset to defaults</v-btn
      >
    </div>

    <v-progress-linear v-if="cellar.loading && !cellar.loaded" indeterminate color="primary" />

    <v-row>
      <v-col v-for="col in columns" :key="col.color" cols="12" md="6">
        <v-card variant="outlined" class="h-100">
          <v-card-item>
            <template #prepend>
              <v-icon icon="mdi-fruit-grapes" :color="WINE_TYPE_COLORS[col.color]" />
            </template>
            <v-card-title>{{ col.title }}</v-card-title>
            <v-card-subtitle>{{ byColor(col.color).length }} varieties</v-card-subtitle>
          </v-card-item>
          <v-card-text>
            <v-text-field
              v-model="newName[col.color]"
              :label="`Add a ${col.color === 'RED' ? 'red' : 'white'} grape`"
              density="compact"
              hide-details
              class="mb-3"
              :disabled="busy"
              @keydown.enter.prevent="add(col.color, newName[col.color])"
            >
              <template #append-inner>
                <v-btn
                  icon="mdi-plus"
                  size="small"
                  variant="text"
                  aria-label="Add"
                  :disabled="!newName[col.color].trim()"
                  @click="add(col.color, newName[col.color])"
                />
              </template>
            </v-text-field>
            <div class="d-flex flex-wrap ga-2">
              <v-chip
                v-for="g in byColor(col.color)"
                :key="g.name"
                :color="WINE_TYPE_COLORS[col.color]"
                variant="tonal"
                :disabled="busy"
                :closable="!usedBy(g)"
                :title="chipTitle(g)"
                @click="switchColor(g)"
                @click:close="remove(g)"
              >
                {{ g.name }}
                <v-badge
                  v-if="usedBy(g)"
                  :content="usedBy(g)"
                  :color="WINE_TYPE_COLORS[col.color]"
                  inline
                  class="ml-1"
                />
              </v-chip>
            </div>
          </v-card-text>
        </v-card>
      </v-col>
    </v-row>

    <v-card v-if="unlisted.length" variant="tonal" class="mt-4">
      <v-card-item>
        <v-card-title>On your wines, not in the list</v-card-title>
        <v-card-subtitle>Add them as red or white grapes</v-card-subtitle>
      </v-card-item>
      <v-card-text class="d-flex flex-wrap ga-2">
        <v-menu v-for="g in unlisted" :key="g">
          <template #activator="{ props }">
            <v-chip v-bind="props" prepend-icon="mdi-plus" :disabled="busy">{{ g }}</v-chip>
          </template>
          <v-list density="compact">
            <v-list-item title="Add as red grape" @click="add('RED', g)" />
            <v-list-item title="Add as white grape" @click="add('WHITE', g)" />
          </v-list>
        </v-menu>
      </v-card-text>
    </v-card>

    <ConfirmDialog
      v-model="resetOpen"
      title="Reset grape list?"
      text="Your changes to the list are discarded and the default red and white grapes come back. Grapes you added that are still used by wines are kept. Wines are not changed."
      :busy="busy"
      @confirm="reset"
    />
  </v-container>
</template>
