// All ISO 3166-1 countries, like the Android app's CountryHelper. Wines and merchants store the
// English country name, so both apps match each other's entries.

const ISO_CODES =
  `AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ
BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC
EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM
HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI
LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE
NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC
SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW
TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW`.split(/\s+/)

export interface Country {
  code: string
  name: string
  flag: string
}

export function flagEmoji(code: string): string {
  if (!/^[A-Z]{2}$/.test(code)) return '🌐'
  return String.fromCodePoint(...[...code].map((c) => 0x1f1e6 + c.charCodeAt(0) - 65))
}

const englishNames = new Intl.DisplayNames(['en'], { type: 'region' })

/** Sorted by English name. */
export const COUNTRIES: Country[] = ISO_CODES.map((code) => ({
  code,
  name: englishNames.of(code) ?? code,
  flag: flagEmoji(code),
})).sort((a, b) => a.name.localeCompare(b.name))

const ALIASES: Record<string, string> = {
  usa: 'US',
  us: 'US',
  'united states of america': 'US',
  uk: 'GB',
  'great britain': 'GB',
  england: 'GB',
  scotland: 'GB',
}

/** The country an entered value means: its name or code, a common alias, or "France / Bordeaux". */
export function findCountry(value: string | null | undefined): Country | undefined {
  const q = (value ?? '').trim().toLowerCase()
  if (!q) return undefined
  return (
    COUNTRIES.find((c) => c.name.toLowerCase() === q || c.code.toLowerCase() === q) ??
    COUNTRIES.find((c) => c.code === ALIASES[q]) ??
    COUNTRIES.find((c) => q.startsWith(c.name.toLowerCase()))
  )
}
