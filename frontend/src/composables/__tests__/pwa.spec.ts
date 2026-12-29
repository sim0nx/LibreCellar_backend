import { afterEach, describe, expect, it, vi } from 'vitest'

import { entryScript, isAppleMobile, newBuildAvailable } from '../pwa'

const page = (name: string) => `<script type="module" crossorigin src="/assets/${name}"></script>`

describe('new build detection', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    document.head.innerHTML = ''
  })

  it('finds the start script of a page', () => {
    expect(entryScript(page('index-Dd7g-_2A.js'))).toBe('/assets/index-Dd7g-_2A.js')
    expect(entryScript('<html></html>')).toBeNull()
  })

  it('compares the running page with the one served now', async () => {
    document.head.innerHTML = page('index-old1.js')
    vi.stubGlobal('fetch', async () => new Response(page('index-old1.js')))
    expect(await newBuildAvailable()).toBe(false)
    vi.stubGlobal('fetch', async () => new Response(page('index-new2.js')))
    expect(await newBuildAvailable()).toBe(true)
    vi.stubGlobal('fetch', async () => new Response('down', { status: 502 }))
    expect(await newBuildAvailable()).toBe(false)
    vi.stubGlobal('fetch', async () => {
      throw new TypeError('offline')
    })
    expect(await newBuildAvailable()).toBe(false)
  })
})

describe('isAppleMobile', () => {
  it('knows iPhones and iPads, also iPads that pretend to be a Mac', () => {
    expect(isAppleMobile({ userAgent: 'Mozilla/5.0 (iPhone; CPU…', maxTouchPoints: 5 })).toBe(true)
    expect(isAppleMobile({ userAgent: 'Mozilla/5.0 (Macintosh; …', maxTouchPoints: 5 })).toBe(true)
    expect(isAppleMobile({ userAgent: 'Mozilla/5.0 (Macintosh; …', maxTouchPoints: 0 })).toBe(false)
    expect(isAppleMobile({ userAgent: 'Mozilla/5.0 (Linux; Android…', maxTouchPoints: 5 })).toBe(
      false,
    )
  })
})
