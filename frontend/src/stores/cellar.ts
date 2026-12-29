import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { grapesApi, merchantsApi, racksApi, sharingApi, winesApi } from '@/api'
import type { CellarLocation, Collection, Grape, Supplier, Wine } from '@/api/types'
import { useNotifyStore } from './notify'

type DataSet = 'wines' | 'racks' | 'merchants' | 'collections' | 'grapes'
const ALL_SETS: DataSet[] = ['wines', 'racks', 'merchants', 'collections', 'grapes']

/**
 * The user's merged view of their own and all shared collections.
 *
 * The backend manages all data: every change is sent as a request and, once accepted,
 * the affected lists are reloaded from the server. Nothing is changed locally.
 */
export const useCellarStore = defineStore('cellar', () => {
  const wines = ref<Wine[]>([])
  const racks = ref<CellarLocation[]>([])
  const merchants = ref<Supplier[]>([])
  const collections = ref<Collection[]>([])
  /** The user's own grape list (the server's defaults until edited) */
  const grapes = ref<Grape[]>([])
  const loading = ref(false)
  const loaded = ref(false)
  /** When the lists were last loaded completely (ms), 0 if never */
  const loadedAt = ref(0)

  const notify = useNotifyStore()

  const winesById = computed(() => new Map(wines.value.map((w) => [w.id, w])))
  const racksById = computed(() => new Map(racks.value.map((r) => [r.id, r])))
  const knownGrapes = computed(() =>
    [...new Set(wines.value.flatMap((w) => splitGrapes(w.varietal)))].sort((a, b) =>
      a.localeCompare(b),
    ),
  )
  const knownCountries = computed(() =>
    [
      ...new Set(
        [...wines.value, ...merchants.value].map((x) => x.country).filter((c): c is string => !!c),
      ),
    ].sort(),
  )
  const hasSharedEntries = computed(() => wines.value.some((w) => w.access && w.access !== 'owner'))

  async function reload(sets: DataSet[] = ALL_SETS) {
    loading.value = true
    try {
      await Promise.all(
        sets.map(async (set) => {
          if (set === 'wines') wines.value = await winesApi.list()
          if (set === 'racks') racks.value = await racksApi.list()
          if (set === 'merchants') merchants.value = await merchantsApi.list()
          if (set === 'collections') collections.value = await sharingApi.collections()
          if (set === 'grapes') grapes.value = await grapesApi.list()
        }),
      )
      loaded.value = true
      if (sets.length === ALL_SETS.length) loadedAt.value = Date.now()
    } catch (err) {
      notify.error(err, 'Loading from the server failed')
    } finally {
      loading.value = false
    }
  }

  async function ensureLoaded() {
    if (!loaded.value && !loading.value) await reload()
  }

  /** Sends one change; on success reloads `sets` and returns true, else reports the error. */
  async function run(
    action: string,
    sets: DataSet[],
    call: () => Promise<unknown>,
  ): Promise<boolean> {
    try {
      await call()
    } catch (err) {
      notify.error(err, `${action} failed`)
      return false
    }
    await reload(sets)
    return true
  }

  function clear() {
    wines.value = []
    racks.value = []
    merchants.value = []
    collections.value = []
    grapes.value = []
    loaded.value = false
  }

  return {
    wines,
    racks,
    merchants,
    collections,
    grapes,
    loading,
    loaded,
    loadedAt,
    winesById,
    racksById,
    knownGrapes,
    knownCountries,
    hasSharedEntries,
    reload,
    ensureLoaded,
    clear,
    saveWine: (wine: Wine, isNew: boolean) =>
      run('Saving wine', ['wines'], () => (isNew ? winesApi.save(wine) : winesApi.update(wine))),
    deleteWine: (id: string) => run('Deleting wine', ['wines'], () => winesApi.remove(id)),
    tickOff: (id: string) => run('Ticking off bottle', ['wines'], () => winesApi.decrement(id)),
    addBottle: (id: string) => run('Adding bottle', ['wines'], () => winesApi.increment(id)),
    assignSlot: (wineId: string, rackId: string | null, row: number | null, col: number | null) =>
      run('Placing bottle', ['wines'], () => winesApi.assignSlot(wineId, rackId, row, col)),
    saveRack: (rack: CellarLocation, isNew: boolean) =>
      // Resizing a rack can free slots on the server, so wines are reloaded too
      run('Saving rack', ['racks', 'wines'], () =>
        isNew ? racksApi.save(rack) : racksApi.update(rack),
      ),
    deleteRack: (id: string) => run('Deleting rack', ['racks', 'wines'], () => racksApi.remove(id)),
    saveMerchant: (merchant: Supplier, isNew: boolean) =>
      run('Saving merchant', ['merchants'], () =>
        isNew ? merchantsApi.save(merchant) : merchantsApi.update(merchant),
      ),
    deleteMerchant: (id: string) =>
      run('Deleting merchant', ['merchants'], () => merchantsApi.remove(id)),
    saveGrapes: (list: Grape[]) => run('Saving grapes', ['grapes'], () => grapesApi.save(list)),
    resetGrapes: () => run('Resetting grapes', ['grapes'], () => grapesApi.reset()),
  }
})

export function splitGrapes(varietal: string | null | undefined): string[] {
  return (varietal ?? '')
    .split(',')
    .map((g) => g.trim())
    .filter(Boolean)
}
