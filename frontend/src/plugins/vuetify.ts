import '@mdi/font/css/materialdesignicons.css'
import 'vuetify/styles'

import { createVuetify } from 'vuetify'

// Colours of the LibreCellar Android app
const brand = {
  primary: '#88253B',
  secondary: '#B8962E',
  error: '#C75D4D',
  success: '#4A7C59',
  warning: '#D99B26',
}

export default createVuetify({
  theme: {
    defaultTheme: 'system',
    themes: {
      light: { colors: { ...brand, background: '#FAF7F5' } },
      dark: {
        dark: true,
        colors: {
          ...brand,
          primary: '#E27B88',
          secondary: '#D4AF37',
          background: '#140D10',
          surface: '#1C1317',
        },
      },
    },
  },
  defaults: {
    VTextField: { variant: 'outlined', density: 'comfortable' },
    VTextarea: { variant: 'outlined', density: 'comfortable' },
    VSelect: { variant: 'outlined', density: 'comfortable' },
    VAutocomplete: { variant: 'outlined', density: 'comfortable' },
    VCombobox: { variant: 'outlined', density: 'comfortable' },
    VNumberInput: { variant: 'outlined', density: 'comfortable' },
    VBtn: { rounded: 'lg' },
    VCard: { rounded: 'lg' },
  },
})
