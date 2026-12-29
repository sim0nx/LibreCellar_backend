import { computed } from 'vue'
import { useDisplay } from 'vuetify'

/** Phone layout: bottom tabs instead of the drawer, forms in full screen, adding wines in steps. */
export function usePhone() {
  const { mdAndUp, smAndDown, xs } = useDisplay()
  return {
    /** Bottom tabs (phones and small tablets) */
    bottomTabs: computed(() => !mdAndUp.value),
    /** Phone-sized in either orientation */
    phone: computed(() => xs.value || (smAndDown.value && window.innerHeight < 500)),
  }
}

/** Height in px the phone reserves at the bottom, e.g. for the iPhone's home indicator. */
export function bottomInset(): number {
  const probe = document.createElement('div')
  probe.style.cssText = 'position:fixed;visibility:hidden;height:env(safe-area-inset-bottom,0px)'
  document.body.append(probe)
  const height = probe.offsetHeight
  probe.remove()
  return height
}
