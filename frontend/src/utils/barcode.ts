import { prepareZXingModule, readBarcodes, type ReaderOptions } from 'zxing-wasm/reader'
import wasmUrl from 'zxing-wasm/reader/zxing_reader.wasm?url'

import type { Wine } from '@/api/types'

/**
 * Barcode reading with zxing-cpp (WebAssembly), entirely on the device. This is the only place that
 * knows the library, so it can be exchanged here.
 */

// From our own server; by default the library would load it from a CDN
prepareZXingModule({
  overrides: {
    locateFile: (path: string, prefix: string) =>
      path.endsWith('.wasm') ? wasmUrl : prefix + path,
  },
})

const OPTIONS: ReaderOptions = {
  // The line codes printed on bottles. No QR codes: on a back label they are mostly links to the
  // winery and would win over the bottle's real barcode.
  formats: ['EAN13', 'EAN8', 'UPCA', 'UPCE', 'Code128', 'Code39', 'ITF14', 'DataBar'],
  tryHarder: true,
  tryRotate: true,
  tryInvert: false,
  maxNumberOfSymbols: 1,
}

/** Loads the decoder ahead of the first camera picture. */
export async function loadBarcodeReader(): Promise<void> {
  await prepareZXingModule({ fireImmediately: true })
}

/**
 * The barcode in a picture, or null if there is none or it is not certain.
 *
 * Small or blurred line codes can be misread as another code with a correct check digit. Such a
 * misread does not survive enlarging the picture, so a code only counts if both sizes agree.
 */
export async function decodeBarcode(image: ImageData): Promise<string | null> {
  const [hit] = await readBarcodes(image, OPTIONS)
  if (!hit?.isValid || !hit.text) return null
  const { topLeft, topRight, bottomLeft, bottomRight } = hit.position
  const xs = [topLeft.x, topRight.x, bottomLeft.x, bottomRight.x]
  const ys = [topLeft.y, topRight.y, bottomLeft.y, bottomRight.y]
  // With the blank margins a line code needs, whichever way it is turned
  const margin = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) / 4
  const [check] = await readBarcodes(
    enlarge(
      image,
      Math.min(...xs) - margin,
      Math.min(...ys) - margin,
      Math.max(...xs) + margin,
      Math.max(...ys) + margin,
    ),
    OPTIONS,
  )
  return check?.isValid && check.text === hit.text ? canonicalBarcode(hit.text) : null
}

/** Part of a picture in double size, in shades of grey, interpolated between the pixels. */
function enlarge(
  { data, width, height }: ImageData,
  left: number,
  top: number,
  right: number,
  bottom: number,
): ImageData {
  const x0 = Math.max(0, Math.floor(left))
  const y0 = Math.max(0, Math.floor(top))
  const w = Math.min(width, Math.ceil(right)) - x0
  const h = Math.min(height, Math.ceil(bottom)) - y0
  const grey = (x: number, y: number) => {
    const i = ((y0 + y) * width + x0 + x) * 4
    return (data[i]! * 3 + data[i + 1]! * 6 + data[i + 2]!) / 10
  }
  const out = new Uint8ClampedArray(w * 2 * h * 2 * 4)
  for (let y = 0; y < h * 2; y++) {
    const sourceY = Math.max(0, (y - 0.5) / 2)
    const upper = Math.floor(sourceY)
    const lower = Math.min(h - 1, upper + 1)
    const toLower = sourceY - upper
    for (let x = 0; x < w * 2; x++) {
      const sourceX = Math.max(0, (x - 0.5) / 2)
      const near = Math.floor(sourceX)
      const far = Math.min(w - 1, near + 1)
      const toFar = sourceX - near
      const value =
        (grey(near, upper) * (1 - toFar) + grey(far, upper) * toFar) * (1 - toLower) +
        (grey(near, lower) * (1 - toFar) + grey(far, lower) * toFar) * toLower
      const i = (y * w * 2 + x) * 4
      out[i] = out[i + 1] = out[i + 2] = value
      out[i + 3] = 255
    }
  }
  return { data: out, width: w * 2, height: h * 2, colorSpace: 'srgb' } as ImageData
}

/**
 * One spelling per barcode: a UPC-A code (12 digits) is the same as the EAN-13 with a 0 in front,
 * and scanners report either.
 */
export function canonicalBarcode(code: string): string {
  const trimmed = code.trim()
  return /^0\d{12}$/.test(trimmed) ? trimmed.slice(1) : trimmed
}

const ACCESS_ORDER = { owner: 0, write: 1, read: 2 }

/**
 * All wines with this barcode: several vintages often share one. In stock first, then own bottles
 * before shared ones, then the newest vintage.
 */
export function winesWithBarcode(wines: Wine[], barcode: string): Wine[] {
  const code = canonicalBarcode(barcode)
  if (!code) return []
  return wines
    .filter((w) => w.barcode && canonicalBarcode(w.barcode) === code)
    .sort(
      (a, b) =>
        Number(b.quantity > 0) - Number(a.quantity > 0) ||
        ACCESS_ORDER[a.access ?? 'owner'] - ACCESS_ORDER[b.access ?? 'owner'] ||
        b.vintage - a.vintage,
    )
}
