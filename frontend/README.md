# LibreCellar web app

Vue 3 + TypeScript single-page app for the LibreCellar backend (the FastAPI project one level up), built with Vite,
Vue Router, Pinia and Vuetify.

```bash
source node_venv/bin/activate   # Node.js from nodeenv, see ../README.md
npm install
npm run dev        # http://localhost:5173, /api is proxied to the backend on :8000
npm run build      # type-check + production build into dist/ (served by the backend at /)
npm run test:unit
npm run lint
```

Layout: `src/api` (typed API client), `src/stores` (Pinia: login, collection data, notifications),
`src/views` (pages), `src/components` (dialogs and shared pieces), `src/utils` (locale-aware formatting).
