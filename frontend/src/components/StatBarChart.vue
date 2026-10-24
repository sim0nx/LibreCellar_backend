<script setup lang="ts">
import { BarChart } from 'echarts/charts'
import { GridComponent, TooltipComponent } from 'echarts/components'
import { graphic, use, type ECElementEvent } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { computed, ref } from 'vue'
import VChart from 'vue-echarts'
import { useTheme } from 'vuetify'

use([BarChart, GridComponent, TooltipComponent, CanvasRenderer])

/** One series of bars in the app's colours; the whole band of a bar is hover- and clickable. */
const props = defineProps<{
  labels: string[]
  values: number[]
  /** Bars grow to the right with labels on the left (for long category names) */
  horizontal?: boolean
  /** Tooltip HTML for the bar at `index` */
  tooltip: (index: number) => string
  clickable?: boolean
  height: number
}>()
const emit = defineEmits<{ select: [index: number] }>()

const theme = useTheme()
const chart = ref<InstanceType<typeof VChart> | null>(null)

function rgba(hex: string, alpha: number) {
  // Theme colours may be short (#fff) or carry an alpha channel (#ffffffde)
  let h = hex.replace('#', '')
  if (h.length <= 4) h = [...h].map((d) => d + d).join('')
  const n = parseInt(h.slice(0, 6), 16)
  return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`
}

const option = computed(() => {
  const c = theme.current.value.colors
  const primary = String(c.primary)
  const surface = String(c.surface)
  const ink = String(c['on-surface'] ?? (theme.current.value.dark ? '#FFFFFF' : '#000000'))
  const muted = rgba(ink, 0.6)
  const hairline = rgba(ink, 0.08)
  const h = props.horizontal
  // Lighter at the baseline, full brand colour at the data end
  const fill = new graphic.LinearGradient(0, h ? 0 : 1, h ? 1 : 0, 0, [
    { offset: 0, color: rgba(primary, 0.55) },
    { offset: 1, color: primary },
  ])
  const categoryAxis = {
    type: 'category' as const,
    data: props.labels,
    inverse: h, // largest first, at the top
    axisTick: { show: false },
    axisLine: { show: !h, lineStyle: { color: rgba(ink, 0.2) } },
    axisLabel: {
      color: muted,
      fontSize: 12,
      margin: 10,
      hideOverlap: true,
      ...(h ? { width: 150, overflow: 'truncate' as const } : {}),
    },
    triggerEvent: props.clickable,
  }
  const valueAxis = {
    type: 'value' as const,
    minInterval: 1,
    splitLine: { lineStyle: { color: hairline, type: 'solid' as const } },
    axisLabel: { color: muted, fontSize: 11 },
  }
  return {
    animationDuration: 700,
    animationEasing: 'cubicOut' as const,
    grid: { left: 8, right: h ? 40 : 12, top: h ? 4 : 24, bottom: 4, containLabel: true },
    xAxis: h ? valueAxis : categoryAxis,
    yAxis: h ? categoryAxis : valueAxis,
    tooltip: {
      trigger: 'axis' as const,
      axisPointer: { type: 'shadow' as const, shadowStyle: { color: rgba(primary, 0.08) } },
      backgroundColor: surface,
      borderColor: rgba(ink, 0.12),
      borderWidth: 1,
      padding: [8, 12],
      textStyle: { color: ink, fontSize: 13 },
      extraCssText: 'border-radius: 10px; box-shadow: 0 6px 24px rgba(0,0,0,.18);',
      formatter: (params: { dataIndex: number }[]) => props.tooltip(params[0]!.dataIndex),
    },
    series: [
      {
        type: 'bar' as const,
        data: props.values,
        barMaxWidth: 24,
        barCategoryGap: '30%',
        cursor: props.clickable ? 'pointer' : 'default',
        itemStyle: { color: fill, borderRadius: h ? [0, 4, 4, 0] : [4, 4, 0, 0] },
        emphasis: {
          itemStyle: { color: primary, shadowBlur: 12, shadowColor: rgba(primary, 0.4) },
        },
        label: {
          show: true,
          position: h ? ('right' as const) : ('top' as const),
          color: muted,
          fontSize: 11,
          fontWeight: 600 as const,
          formatter: ({ value }: { value: number }) => (value ? String(value) : ''),
        },
      },
    ],
  }
})

/** A click anywhere in a bar's band (not only on the bar) selects it */
function onClick(e: { offsetX: number; offsetY: number }) {
  if (!props.clickable || !chart.value) return
  const point = chart.value.convertFromPixel({ gridIndex: 0 }, [e.offsetX, e.offsetY]) as
    number[] | undefined
  if (!point || !chart.value.containPixel({ gridIndex: 0 }, [e.offsetX, e.offsetY])) return
  const index = Math.round(point[props.horizontal ? 1 : 0]!)
  if (index >= 0 && index < props.labels.length) emit('select', index)
}

/** Category axis labels are clickable too */
function onLabelClick(e: ECElementEvent) {
  if (!props.clickable || e.componentType !== (props.horizontal ? 'yAxis' : 'xAxis')) return
  const index = props.labels.indexOf(String(e.value))
  if (index >= 0) emit('select', index)
}
</script>

<template>
  <v-chart
    ref="chart"
    :option="option"
    :style="{ height: `${height}px` }"
    :class="{ clickable }"
    autoresize
    @zr:click="onClick"
    @click="onLabelClick"
  />
</template>

<style scoped>
.clickable :deep(canvas) {
  cursor: pointer;
}
</style>
