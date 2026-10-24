import { imagesApi } from '@/api'

// Pictures need the login token, so <img src> cannot load them directly: they are fetched
// once and shown through object URLs
const cache = new Map<string, Promise<string | null>>()

export function isUploadedPicture(photoUrl: string | null | undefined): photoUrl is string {
  // Presets and device-local paths/URIs from the Android app are not server pictures
  return !!photoUrl && !photoUrl.startsWith('preset_') && !/[/:]/.test(photoUrl)
}

export function pictureUrl(filename: string): Promise<string | null> {
  let url = cache.get(filename)
  if (!url) {
    url = imagesApi
      .fetch(filename)
      .then((blob) => URL.createObjectURL(blob))
      .catch(() => {
        cache.delete(filename)
        return null
      })
    cache.set(filename, url)
  }
  return url
}
