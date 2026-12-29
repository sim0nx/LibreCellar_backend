// @vitest-environment node
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { beforeAll, describe, expect, it } from 'vitest'
import { prepareZXingModule, readBarcodes } from 'zxing-wasm/reader'
import { writeBarcode, prepareZXingModule as prepareWriter } from 'zxing-wasm/writer'

import type { Wine } from '@/api/types'
import { canonicalBarcode, decodeBarcode, winesWithBarcode } from '../barcode'

const wasm = (name: string) => {
  const buffer = readFileSync(createRequire(import.meta.url).resolve(`zxing-wasm/${name}`))
  return buffer.buffer.slice(buffer.byteOffset, buffer.byteOffset + buffer.byteLength)
}

/** Draws a line code into a grey camera-like picture. */
async function picture(
  text: string,
  format: 'EAN13' | 'EAN8' | 'UPCA' | 'Code128' | 'QRCode',
  { scale = 3, noise = 0, blur = 0, rotate = false } = {},
): Promise<ImageData> {
  const { symbol } = await writeBarcode(text, { format })
  const margin = 40
  const w = symbol.width * scale + 2 * margin
  const h = symbol.height * scale + 2 * margin
  let grey = new Float32Array(w * h).fill(210)
  for (let y = 0; y < symbol.height * scale; y++) {
    for (let x = 0; x < symbol.width * scale; x++) {
      const dark = symbol.data[Math.floor(y / scale) * symbol.width + Math.floor(x / scale)] === 0
      grey[(y + margin) * w + x + margin] = dark ? 50 : 210
    }
  }
  for (let pass = 0; pass < blur; pass++) {
    grey = grey.map((v, i) => (v + (grey[i - 1] ?? v) + (grey[i + 1] ?? v)) / 3)
  }
  let seed = 7
  const random = () => (seed = (seed * 16807) % 2147483647) / 2147483647 - 0.5
  const [outW, outH] = rotate ? [h, w] : [w, h]
  const data = new Uint8ClampedArray(outW * outH * 4)
  for (let y = 0; y < outH; y++) {
    for (let x = 0; x < outW; x++) {
      const v = (rotate ? grey[x * w + y]! : grey[y * w + x]!) + random() * noise
      data.set([v, v, v, 255], (y * outW + x) * 4)
    }
  }
  return { data, width: outW, height: outH, colorSpace: 'srgb' } as ImageData
}

describe('decodeBarcode', () => {
  beforeAll(() => {
    prepareZXingModule({ overrides: { wasmBinary: wasm('reader/zxing_reader.wasm') } })
    prepareWriter({ overrides: { wasmBinary: wasm('writer/zxing_writer.wasm') } })
  })

  it('reads the codes found on bottles', async () => {
    expect(await decodeBarcode(await picture('3421580001015', 'EAN13'))).toBe('3421580001015')
    expect(await decodeBarcode(await picture('96385074', 'EAN8'))).toBe('96385074')
    expect(await decodeBarcode(await picture('036000291452', 'UPCA'))).toBe('036000291452')
    expect(await decodeBarcode(await picture('LOT-42', 'Code128'))).toBe('LOT-42')
  })

  it('copes with rotated, noisy and slightly blurred pictures', async () => {
    const code = '3421580001015'
    expect(await decodeBarcode(await picture(code, 'EAN13', { rotate: true }))).toBe(code)
    expect(await decodeBarcode(await picture(code, 'EAN13', { noise: 70 }))).toBe(code)
    expect(await decodeBarcode(await picture(code, 'EAN13', { blur: 2, noise: 20 }))).toBe(code)
  })

  it('rejects a misread with a correct check digit', async () => {
    // One line of a camera picture of 3421580001015, too small and blurred: read on its own, the
    // library reports another valid code here
    const line =
      'c4dae3e6e3e4ded4d9dfdadcdbdddfe6e8e1dededbdee0dee0dfdcded58a5084b8874e7eba864d82c6d9' +
      'dfe0d39148333879c1dad08d4c7ecad7d28f3b282e70b3863e2f3674c0d6d08b3d242d6cb39042271f21' +
      '3980c7dad1895286c4dae2e5d995557fc3dacf90567dbecdd8e0cb8746363773b38b5279b3824b7cb493' +
      '5677b2924c2c211f286bbacbc99a566faf8a3b2021263066b8d7d297506dab8b43334075bfd9d39b482a' +
      '2766ac893b26272a3976c1d2cd944b6db4883b2c326bbacdc994442f3467ad8d4c72bdd3d194452a2321' +
      '2f63b399506dac94506dc0ddddd8dde3e6e2dcdad9dde1e4e6e1e2e0dadbdddee2e7e1dde6ecdd'
    const pixels = line.match(/../g)!.map((hex) => parseInt(hex, 16))
    const image = {
      data: Uint8ClampedArray.from({ length: pixels.length * 60 * 4 }, (_, i) =>
        i % 4 === 3 ? 255 : pixels[Math.floor(i / 4) % pixels.length]!,
      ),
      width: pixels.length,
      height: 60,
    } as ImageData
    const [misread] = await readBarcodes(image, { formats: ['EAN13'], tryHarder: true })
    expect(misread?.isValid).toBe(true)
    expect(misread?.text).not.toBe('3421580001015')
    expect(await decodeBarcode(image)).toBeNull()
  })

  it('finds nothing in an empty picture and ignores QR codes', async () => {
    const empty = { data: new Uint8ClampedArray(4e4).fill(200), width: 100, height: 100 }
    expect(await decodeBarcode(empty as ImageData)).toBeNull()
    expect(await decodeBarcode(await picture('https://winery.example', 'QRCode'))).toBeNull()
  })
})

describe('winesWithBarcode', () => {
  const wine = (id: string, fields: Partial<Wine>) =>
    ({ id, name: id, vintage: 2020, quantity: 1, access: 'owner', ...fields }) as Wine

  it('treats a UPC-A code and its EAN-13 form as the same', () => {
    expect(canonicalBarcode(' 0036000291452 ')).toBe('036000291452')
    expect(canonicalBarcode('3421580001015')).toBe('3421580001015')
    const wines = [wine('a', { barcode: '0036000291452' })]
    expect(winesWithBarcode(wines, '036000291452').map((w) => w.id)).toEqual(['a'])
  })

  it('lists every vintage: in stock, then own bottles, then the newest', () => {
    const wines = [
      wine('empty', { barcode: '1', quantity: 0, vintage: 2024 }),
      wine('shared', { barcode: '1', access: 'read', vintage: 2023 }),
      wine('old', { barcode: '1', vintage: 2015 }),
      wine('new', { barcode: ' 1 ', vintage: 2019 }),
      wine('other', { barcode: '2' }),
      wine('none', { barcode: null }),
    ]
    expect(winesWithBarcode(wines, '1').map((w) => w.id)).toEqual(['new', 'old', 'shared', 'empty'])
    expect(winesWithBarcode(wines, '  ')).toEqual([])
  })
})
