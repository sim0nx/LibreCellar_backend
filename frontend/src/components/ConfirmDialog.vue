<script setup lang="ts">
/** Confirmation for destructive actions. */
withDefaults(
  defineProps<{ title: string; text: string; confirmLabel?: string; busy?: boolean }>(),
  { confirmLabel: 'Delete', busy: false },
)
const open = defineModel<boolean>({ required: true })
const emit = defineEmits<{ confirm: [] }>()
</script>

<template>
  <v-dialog v-model="open" max-width="460">
    <v-card :title="title">
      <v-card-text>
        {{ text }}
        <slot />
      </v-card-text>
      <v-card-actions>
        <v-spacer />
        <v-btn @click="open = false">Cancel</v-btn>
        <v-btn color="error" variant="flat" :loading="busy" @click="emit('confirm')">{{
          confirmLabel
        }}</v-btn>
      </v-card-actions>
    </v-card>
  </v-dialog>
</template>
