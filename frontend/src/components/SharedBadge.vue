<script setup lang="ts">
import { computed } from 'vue'

import type { SharedEntry } from '@/api/types'

/**
 * Unobtrusive marker for entries of shared collections: read-only entries get a small lock
 * and the owner's name; read/write shared entries (a household collection) look like own ones
 * unless `showWritable` is set.
 */
const props = withDefaults(
  defineProps<{ entry: SharedEntry; showWritable?: boolean; iconOnly?: boolean }>(),
  {
    showWritable: false,
    iconOnly: false,
  },
)

const visible = computed(
  () => props.entry.access === 'read' || (props.showWritable && props.entry.access === 'write'),
)
const readOnly = computed(() => props.entry.access === 'read')
const text = computed(() =>
  readOnly.value ? `${props.entry.owner} · read-only` : `${props.entry.owner}'s collection`,
)
</script>

<template>
  <span v-if="visible" class="shared-badge text-medium-emphasis" :title="text">
    <v-icon :icon="readOnly ? 'mdi-lock-outline' : 'mdi-account-multiple-outline'" size="x-small" />
    <span v-if="!iconOnly" class="ml-1">{{ text }}</span>
  </span>
</template>

<style scoped>
.shared-badge {
  display: inline-flex;
  align-items: center;
  font-size: 0.75rem;
  opacity: 0.75;
}
</style>
