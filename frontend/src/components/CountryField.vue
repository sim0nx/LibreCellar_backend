<script setup lang="ts">
import { computed } from 'vue'

import { useCellarStore } from '@/stores/cellar'
import { COUNTRIES, findCountry } from '@/utils/countries'

/** Country picker with autocomplete over all countries; those already in use come first. */
const model = defineModel<string | null>({ required: true })
defineProps<{ label?: string }>()

const cellar = useCellarStore()

const inUse = computed(
  () =>
    new Set(cellar.knownCountries.map((c) => findCountry(c)?.code).filter((c): c is string => !!c)),
)

const items = computed(() => {
  const all = COUNTRIES.map((c) => ({
    title: c.name,
    value: c.name,
    flag: c.flag,
    inUse: inUse.value.has(c.code),
  }))
  const sorted = [...all.filter((c) => c.inUse), ...all.filter((c) => !c.inUse)]
  // Keep a stored value that is no known country selectable instead of dropping it
  const stored = model.value?.trim()
  if (stored && !findCountry(stored))
    sorted.unshift({ title: stored, value: stored, flag: '🌐', inUse: true })
  return sorted
})

/** A country code or alias is shown as the country's name. */
const value = computed({
  get: () => (model.value ? (findCountry(model.value)?.name ?? model.value) : null),
  set: (v: string | null) => (model.value = v || null),
})
const flag = computed(() => (value.value ? (findCountry(value.value)?.flag ?? '🌐') : undefined))
</script>

<template>
  <v-autocomplete
    v-model="value"
    :items="items"
    :label="label ?? 'Country'"
    clearable
    auto-select-first
  >
    <template v-if="flag" #prepend-inner>
      <span class="flag">{{ flag }}</span>
    </template>
    <template #item="{ props: itemProps, item }">
      <v-list-item v-bind="itemProps">
        <template #prepend>
          <span class="flag mr-3">{{ item.flag }}</span>
        </template>
        <template v-if="item.inUse" #append>
          <v-icon icon="mdi-star" size="x-small" color="secondary" title="In use" />
        </template>
      </v-list-item>
    </template>
  </v-autocomplete>
</template>

<style scoped>
.flag {
  font-size: 1.2rem;
  line-height: 1;
}
</style>
