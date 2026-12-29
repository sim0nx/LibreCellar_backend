<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

import { decodeBarcode, loadBarcodeReader } from '@/utils/barcode'

/** Live camera picture that reports the first barcode seen; the camera is off once unmounted. */
const emit = defineEmits<{ scanned: [barcode: string] }>()

const video = ref<HTMLVideoElement | null>(null)
const problem = ref<string | null>(null)
const starting = ref(true)
const torch = ref<boolean | null>(null) // null: this camera has no light

let stream: MediaStream | null = null
let timer: number | undefined
let stopped = false
let lastSeen: string | null = null
const canvas = document.createElement('canvas')

const DECODE_EVERY_MS = 120
/** Longest side of the picture given to the decoder; larger camera pictures are scaled down */
const MAX_SIDE = 1920

function describe(err: unknown): string {
  const name = err instanceof DOMException ? err.name : ''
  if (name === 'NotAllowedError')
    return 'LibreCellar may not use the camera. Allow it in the browser or app settings, then try again.'
  if (name === 'NotFoundError' || name === 'OverconstrainedError') return 'No camera found.'
  if (name === 'NotReadableError') return 'The camera is in use by another app.'
  return `The camera could not be started: ${err instanceof Error ? err.message : String(err)}`
}

async function start() {
  problem.value = null
  starting.value = true
  if (!navigator.mediaDevices?.getUserMedia) {
    problem.value = 'Browsers allow the camera only over HTTPS. Type the barcode instead.'
    starting.value = false
    return
  }
  try {
    const [media] = await Promise.all([
      navigator.mediaDevices.getUserMedia({
        audio: false,
        video: {
          facingMode: { ideal: 'environment' },
          width: { ideal: 1920 },
          height: { ideal: 1080 },
        },
      }),
      loadBarcodeReader(),
    ])
    // Closed while the permission question was open
    if (stopped || !video.value) {
      media.getTracks().forEach((t) => t.stop())
      return
    }
    stream = media
    video.value.srcObject = media
    await video.value.play()
    const track = media.getVideoTracks()[0]
    const capabilities = (track?.getCapabilities?.() ?? {}) as { torch?: boolean }
    torch.value = capabilities.torch ? false : null
    next()
  } catch (err) {
    stop()
    // Leaving the page interrupts play(); nobody is there to read about it
    if (!stopped) problem.value = describe(err)
  } finally {
    starting.value = false
  }
}

function stop() {
  window.clearTimeout(timer)
  stream?.getTracks().forEach((t) => t.stop())
  stream = null
  torch.value = null
}

function next() {
  timer = window.setTimeout(look, DECODE_EVERY_MS)
}

/** Decodes the middle of the current picture (what the frame on screen shows). */
async function look() {
  const v = video.value
  if (!v || !stream) return
  if (v.videoWidth && v.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA) {
    // The visible part: the picture is cropped to the element (object-fit: cover)
    const cover = Math.max(v.clientWidth / v.videoWidth, v.clientHeight / v.videoHeight)
    // Whole pixels: anything else makes the browser blur the picture, enough to misread fine bars
    const sw = Math.round(Math.min(v.videoWidth, v.clientWidth / cover))
    const sh = Math.round(Math.min(v.videoHeight, v.clientHeight / cover))
    const scale = Math.min(1, MAX_SIDE / Math.max(sw, sh))
    canvas.width = Math.round(sw * scale)
    canvas.height = Math.round(sh * scale)
    const context = canvas.getContext('2d', { willReadFrequently: true })
    if (context) {
      const { width, height } = canvas
      context.drawImage(
        v,
        Math.floor((v.videoWidth - sw) / 2),
        Math.floor((v.videoHeight - sh) / 2),
        sw,
        sh,
        0,
        0,
        width,
        height,
      )
      const code = await decodeBarcode(context.getImageData(0, 0, width, height)).catch(() => null)
      if (!stream) return
      // The same code in two pictures in a row, on top of the check in decodeBarcode
      if (code && code === lastSeen) {
        stop()
        navigator.vibrate?.(60)
        emit('scanned', code)
        return
      }
      lastSeen = code ?? lastSeen
    }
  }
  next()
}

async function toggleTorch() {
  const track = stream?.getVideoTracks()[0]
  if (!track || torch.value === null) return
  const on = !torch.value
  try {
    await track.applyConstraints({ advanced: [{ torch: on } as MediaTrackConstraintSet] })
    torch.value = on
  } catch {
    torch.value = null
  }
}

/** Phones stop the camera of an app in the background; start it again on return. */
function onVisibility() {
  if (document.visibilityState === 'hidden') stop()
  else if (!stream && !problem.value) start()
}

onMounted(() => {
  document.addEventListener('visibilitychange', onVisibility)
  start()
})
onBeforeUnmount(() => {
  stopped = true
  document.removeEventListener('visibilitychange', onVisibility)
  stop()
})
</script>

<template>
  <div class="scanner rounded-lg">
    <video v-show="!problem" ref="video" muted playsinline autoplay />
    <v-progress-circular v-if="starting" indeterminate color="white" class="centered" />
    <div v-else-if="problem" class="centered problem">
      <v-icon icon="mdi-camera-off-outline" size="40" />
      <p class="my-3">{{ problem }}</p>
      <v-btn variant="outlined" @click="start">Try again</v-btn>
    </div>
    <div v-else class="target" aria-hidden="true" />
    <v-btn
      v-if="torch !== null"
      :icon="torch ? 'mdi-flashlight-off' : 'mdi-flashlight'"
      class="torch"
      size="small"
      :aria-label="torch ? 'Turn the light off' : 'Turn the light on'"
      @click="toggleTorch"
    />
  </div>
</template>

<style scoped>
.scanner {
  position: relative;
  overflow: hidden;
  height: min(60vh, 420px);
  background: #000;
  color: #fff;
}
video {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.centered {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
}
.problem {
  width: 85%;
  text-align: center;
}
.target {
  position: absolute;
  inset: 28% 10%;
  border: 2px solid rgb(var(--v-theme-secondary));
  border-radius: 12px;
  box-shadow: 0 0 0 100vmax rgb(0 0 0 / 35%);
}
.torch {
  position: absolute;
  right: 12px;
  bottom: 12px;
}
</style>
