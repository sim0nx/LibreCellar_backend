// Types mirroring the FastAPI backend schemas (backend/models.py)

/** "owner": own collection; "write"/"read": a collection shared with the user. */
export type Access = 'owner' | 'write' | 'read'
export type SharePermission = 'read' | 'write'

/** Added by the backend to every wine, rack and merchant. */
export interface SharedEntry {
  owner?: string
  access?: Access
}

export const WINE_TYPES = ['RED', 'WHITE', 'ROSE', 'SPARKLING', 'DESSERT', 'FORTIFIED'] as const
export type WineType = (typeof WINE_TYPES)[number]

export const PRICE_TIERS = ['CHEAP', 'NORMAL', 'MEDIUM', 'EXPENSIVE', 'VERY_EXPENSIVE'] as const
export type PriceTier = (typeof PRICE_TIERS)[number]

export interface Wine extends SharedEntry {
  id: string
  name: string
  vintage: number
  country?: string | null
  region?: string | null
  /** Comma-separated grape varieties */
  varietal?: string | null
  producer?: string | null
  wine_type: WineType
  purchase_date?: string | null
  alcohol_percent?: number | null
  size: string
  tasting_rating?: number | null
  comments?: string | null
  purchase_price?: number | null
  /** ISO 4217 code of purchase_price; null when none was given */
  currency?: string | null
  purchase_location?: string | null
  /** Filename of an uploaded picture (GET /api/images/{filename}) */
  photo_url?: string | null
  /** Optional picture of the back label */
  photo_back_url?: string | null
  barcode?: string | null
  price_tier: PriceTier
  quantity: number
  location_id?: string | null
  slot_row?: number | null
  slot_column?: number | null
  slot_label?: string | null
}

export type GrapeColor = 'RED' | 'WHITE'

/** A grape variety of the user's own list */
export interface Grape {
  name: string
  color: GrapeColor
}

export interface CellarLocation extends SharedEntry {
  id: string
  name: string
  rows: number
  columns: number
  description?: string | null
  temperature_celsius?: number | null
  humidity_percent?: number | null
  color_hex: string
}

export interface Supplier extends SharedEntry {
  id: string
  name: string
  contact_name?: string | null
  email?: string | null
  phone?: string | null
  website?: string | null
  city?: string | null
  country?: string | null
  notes?: string | null
  /** One of the merchant types offered by the apps, "Wine Merchant" by default */
  type: string
  /** ISO date (yyyy-MM-dd); the server sets today's date when a new merchant has none */
  date_added?: string | null
}

export interface InventoryChange {
  wine_id: string
  previous_quantity: number
  remaining_quantity: number
  message: string
}

export interface UserInfo {
  username: string
  is_admin: boolean
  default_collection: string | null
  /** Id of the rack the cellar opens with; null when none is chosen */
  default_location: string | null
  first_name: string | null
  last_name: string | null
  email: string | null
  /** False: logs in through the OIDC provider only */
  has_password: boolean
  oidc_connected: boolean
  created_at: string | null
  last_activity_at: string | null
}

export interface LoginResponse {
  token: string
  expires_at: string
  user: UserInfo
}

export interface LoginMethods {
  /** Login through the OIDC provider, if set up */
  oidc: { name: string } | null
}

/** Outcome of a login through the OIDC provider, see backend/models.py */
export interface OidcResult {
  status: 'ok' | 'link' | 'pending' | 'disabled'
  login: LoginResponse | null
  email: string | null
}

export interface ApiKey {
  key_id: string
  name: string
  can_write: boolean
  created_at: string
  expires_at: string | null
  last_used_at: string | null
}

export interface NewApiKey {
  name: string
  can_write: boolean
  expires_at: string | null
}

export interface Collection {
  owner: string
  permission: Access
}

export interface Share {
  username: string
  permission: SharePermission
  created_at: string
}

export interface UserStats {
  wines: number
  bottles: number
  racks: number
  merchants: number
}

export interface AdminUser {
  username: string
  first_name: string | null
  last_name: string | null
  email: string | null
  is_admin: boolean
  is_active: boolean
  /** New account from an OIDC login that no admin has enabled yet */
  awaiting_approval: boolean
  has_password: boolean
  oidc_connected: boolean
  created_at: string
  last_activity_at: string | null
  stats: UserStats
}

export interface ProfileFields {
  first_name: string | null
  last_name: string | null
  email: string | null
}
