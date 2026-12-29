/**
 * Page to open after the login, from the address bar: only pages of this app. Browsers read
 * "//host" and "/\host" as another site.
 */
export function localPath(value: unknown): string {
  return typeof value === 'string' && /^\/(?![/\\])/.test(value) ? value : '/wines'
}
