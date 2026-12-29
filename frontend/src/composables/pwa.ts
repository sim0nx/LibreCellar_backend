import { computed, ref } from 'vue'

/** Installing the web app on the device, and noticing when the server has a newer build. */

/** Chrome's install event; not in the DOM typings because other browsers do not have it. */
interface InstallPromptEvent extends Event {
  prompt: () => Promise<{ outcome: 'accepted' | 'dismissed' }>
}

const installPrompt = ref<InstallPromptEvent | null>(null)
const installed = ref(false)

/** iPhones and iPads; iPadOS pretends to be a Mac, but Macs have no touch screen. */
export function isAppleMobile(nav: Pick<Navigator, 'userAgent' | 'maxTouchPoints'> = navigator) {
  return (
    /iPhone|iPad|iPod/.test(nav.userAgent) ||
    (nav.userAgent.includes('Macintosh') && nav.maxTouchPoints > 1)
  )
}

function runsInstalled(): boolean {
  return (
    window.matchMedia('(display-mode: standalone)').matches ||
    (navigator as { standalone?: boolean }).standalone === true
  )
}

/** Call once at start-up: the browser fires its install event early and only once. */
export function setupPwa() {
  installed.value = runsInstalled()
  window.addEventListener('beforeinstallprompt', (event) => {
    event.preventDefault()
    installPrompt.value = event as InstallPromptEvent
  })
  window.addEventListener('appinstalled', () => {
    installed.value = true
    installPrompt.value = null
  })
  // Not in development, where it would only get in the way of Vite
  if (import.meta.env.PROD && 'serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js').catch(() => {
      // Plain HTTP or blocked: the web app works the same, it just cannot be installed
    })
  }
}

export function useInstall() {
  /** 'prompt': the browser asks; 'manual': iPhone/iPad, through the Share menu; null: not possible */
  const installMode = computed<'prompt' | 'manual' | null>(() => {
    if (installed.value) return null
    if (installPrompt.value) return 'prompt'
    return isAppleMobile() ? 'manual' : null
  })

  async function install() {
    const event = installPrompt.value
    if (!event) return
    // The event can be used only once
    installPrompt.value = null
    await event.prompt()
  }

  return { installMode, install }
}

/** Name of the start script in a page; it changes with every build. */
export function entryScript(html: string): string | null {
  return /\/assets\/index-[\w-]+\.js/.exec(html)?.[0] ?? null
}

/** True when the server serves another build than the one running (installed apps stay open for days). */
export async function newBuildAvailable(): Promise<boolean> {
  const running = entryScript(document.documentElement.outerHTML)
  if (!running) return false
  try {
    const resp = await fetch('/', { cache: 'no-store' })
    const served = resp.ok ? entryScript(await resp.text()) : null
    return served !== null && served !== running
  } catch {
    return false
  }
}
