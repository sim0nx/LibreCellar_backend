import { expect, it } from 'vitest'

import { localPath } from '../redirect'

it('only redirects within the app', () => {
  expect(localPath('/wines/42?x=1')).toBe('/wines/42?x=1')
  for (const bad of ['//evil.example', '/\\evil.example', 'https://evil.example', '', null, ['/a']])
    expect(localPath(bad)).toBe('/wines')
})
