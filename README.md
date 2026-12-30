<p align="center">
  <img src="docs/logo.png" alt="LibreCellar" width="128">
</p>

<h1 align="center">LibreCellar Server</h1>

<p align="center">
  <b>Your wine cellar, on your own server.</b>
</p>

---

LibreCellar is an open source wine cellar manager for people who want to keep their data at home. This is its
server: a small, self-hosted backend that stores your cellar and serves a web app, run on a home server, a NAS
or a Raspberry Pi.

It works together with the [LibreCellar Android app](https://github.com/sim0nx/LibreCellar). There is no
LibreCellar cloud and no account with us: the apps talk only to the server you run.

## Features

- **Inventory**: wines, vintages, bottles in stock, ratings, prices, notes and merchants
- **Cellar layout**: racks as a grid, with every bottle in its slot
- **Pictures**: front and back label photos, stored on your server
- **Households**: multiple users, and collections shared read-only or read/write
- **Web app**: the same features in the browser, plus user administration for admins; installs on phones like a
  native app, with barcode scanning through the camera
- **Statistics** about your collection
- **Single sign-on** through an OpenID Connect provider, if you have one, and **API keys** for scripts

## Privacy

Your cellar data and pictures are stored in your own database and folder. The server makes no connections to
outside services (only to your OpenID Connect provider, if you set one up), and the web app loads nothing from other sites. Everything is under your control.

## Running (development)

```bash
uv sync
cd frontend && source node_venv/bin/activate && npm run build && cd ..   # once, see "Web app"
uv run uvicorn main:app --reload
```

The web app is then available at `http://localhost:8000/`, the API under `/api/` (docs at `/docs`).
`uv run python main.py` does the same. Both are meant for development only: they reload on code changes. For a
server that others use, see [Production](#production).

## Configuration

Environment variables:

| Variable | Default | Meaning |
| :--- | :--- | :--- |
| `DATABASE_URL` | `sqlite:///./librecellar.db` | SQLAlchemy database URL |
| `LIBRECELLAR_IMAGE_DIR` | `./data/images` | Where bottle pictures are stored (one subfolder per owner) |
| `LIBRECELLAR_AUTO_MIGRATE` | `1` | Run `alembic upgrade head` on startup; set to `0` to manage migrations manually |
| `LIBRECELLAR_FRONTEND_DIST` | `./frontend/dist` | Built web app served at `/` |
| `LIBRECELLAR_SESSION_DAYS` | `14` | How long a login stays valid without use |
| `LIBRECELLAR_CONFIG` | `./config.yaml` | Settings file, see below |
| `LIBRECELLAR_OIDC_CLIENT_SECRET` | none | Secret for single sign-on, instead of `oidc.client_secret` in the settings file |

Further settings go in `config.yaml` next to `main.py` (copy `config.yaml_sample`). Without that file the
defaults apply:

| Setting | Default | Meaning |
| :--- | :--- | :--- |
| `cors.allow_origins` | none | Origins of other web pages allowed to call the API from a browser. Not needed for the Android app or the web app served by this server. |
| `cors.allow_credentials` | `false` | Allow cookies and other credentials in such cross-origin requests |
| `oidc.*` | off | Login through an OpenID Connect provider, see [Single sign-on](#single-sign-on) |

Bottle pictures are limited to 20 MB per upload.

## Production

Run the server with [granian](https://github.com/emmett-framework/granian) on localhost and put a reverse proxy
with HTTPS in front of it. The Android app and the web app send passwords and login tokens, so plain HTTP should
only ever be used inside your own network.

### systemd

`contrib/librecellar.service` runs the server as user `librecellar` from `/opt/librecellar`, with data in
`/var/lib/librecellar`:

```bash
# as root, with the project in /opt/librecellar
useradd --system --home-dir /var/lib/librecellar --create-home librecellar
cd /opt/librecellar && uv sync --no-dev
# Web app: build it as described in "Web app" (here or elsewhere) so frontend/dist exists
cp contrib/librecellar.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now librecellar
sudo -u librecellar env DATABASE_URL=sqlite:////var/lib/librecellar/librecellar.db \
    .venv/bin/python -m backend.cli create-user alice --admin
```

The service listens on `127.0.0.1:8000` with a single worker: SQLite and the migrations at startup expect one
process.

### Reverse proxy

Allow request bodies of at least 20 MB, so picture uploads reach the server's own limit.

**nginx**

```nginx
server {
    listen 80;
    server_name cellar.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl;
    http2 on;
    server_name cellar.example.com;

    ssl_certificate     /etc/letsencrypt/live/cellar.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/cellar.example.com/privkey.pem;

    client_max_body_size 25m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

**Apache** (modules `proxy`, `proxy_http`, `ssl`, `headers`)

```apache
<VirtualHost *:80>
    ServerName cellar.example.com
    Redirect permanent / https://cellar.example.com/
</VirtualHost>

<VirtualHost *:443>
    ServerName cellar.example.com

    SSLEngine on
    SSLCertificateFile    /etc/letsencrypt/live/cellar.example.com/fullchain.pem
    SSLCertificateKeyFile /etc/letsencrypt/live/cellar.example.com/privkey.pem

    LimitRequestBody 26214400

    ProxyPreserveHost On
    ProxyPass        / http://127.0.0.1:8000/
    ProxyPassReverse / http://127.0.0.1:8000/
    RequestHeader set X-Forwarded-Proto "https"
</VirtualHost>
```

## Web app

The frontend lives in `frontend/` (Vue 3, TypeScript, Vite, Vue Router, Pinia, Vuetify). Node.js comes from a
`nodeenv` virtual environment in `frontend/node_venv` (nodeenv is a dev dependency of this project):

```bash
uv sync
uv run nodeenv --node=26.15.1 --prebuilt frontend/node_venv   # Node.js 26 LTS, once
cd frontend
source node_venv/bin/activate
npm install
npm run dev          # development server on :5173, proxies /api to the backend on :8000
npm run build        # type-check and build into frontend/dist, served by the backend at /
npm run test:unit    # unit tests (Vitest)
npm run lint         # oxlint + ESLint
```

Features: wines (search, filters, cards/table, add/edit with picture upload and currency, tick off/add bottles),
cellar racks with a clickable slot grid, merchants, sharing (invite with username autocomplete), the own profile and,
for admins, user administration with per-user statistics. Like the Android app it keeps no data of its own: every
change is sent to the API and the lists are reloaded from the server. Numbers, prices and dates follow the browser's
locale.

### On the phone

The web app can be installed on Android, iPhone and iPad and then looks like a native app: own icon, full screen,
tabs at the bottom.

- **Install:** *More → Install app* (Chrome, Edge), or on iPhone and iPad *Share → Add to Home Screen*.
- **Scan:** the camera finds a bottle by its barcode, shows its slot and stock and ticks it off; unknown barcodes lead
  to a new wine. Barcodes are read on the phone with [zxing-cpp](https://github.com/zxing-cpp/zxing-cpp), which your
  own server delivers; no picture is sent anywhere.
- **HTTPS is required** for both: browsers allow the camera and installing only with a certificate the phone trusts
  (see [Reverse proxy](#reverse-proxy)).
- It works online only. Without a connection to the server it says so; no wine data is kept on the phone.

## Users

- The Android app and the web app log in once (`POST /api/auth/login`) and then send
  `Authorization: Bearer <token>`; only a SHA-256 of the token is stored server-side (`POST /api/auth/logout` ends
  it). HTTP Basic credentials are accepted too, for scripts and `curl`. Requests carrying `X-Requested-With` get no
  `WWW-Authenticate` challenge, so browsers never show their own login dialog.
- Passwords are hashed with **argon2** (argon2id); hashes with outdated parameters are renewed on the next
  successful login. Verified Basic credentials are cached in memory for 5 minutes, so scripts do not pay the
  argon2 cost on every request.
- Each user has first name, last name and e-mail, plus automatically set UTC timestamps: `created_at` and
  `last_activity_at` (any authenticated request, updated at most once a minute).

Own profile: `GET/PUT /api/me`, `PUT /api/me/password`, `DELETE /api/me` (body `{"password": ...}`; deletes the account
and everything related to it).

User administration (admins): `GET/POST /api/admin/users`, `GET/PUT/DELETE /api/admin/users/{username}`,
`PUT /api/admin/users/{username}/password` (resets to a password the admin enters, ends the user's logins and deletes
their API keys).
The list includes per-user statistics (wines, bottles, racks, merchants). The last active admin cannot be deleted,
demoted or disabled.

Create users on the server:

```bash
uv run python -m backend.cli create-user alice --admin
uv run python -m backend.cli set-password alice
uv run python -m backend.cli list-users
```

### Single sign-on

The web app can offer "Log in with ..." for an OpenID Connect provider such as Authentik, Keycloak or Authelia.
Usernames and passwords keep working next to it; the Android app uses those only.

1. At the provider, create a confidential client (authorization code flow, PKCE) with the redirect URI
   `https://cellar.example.com/api/auth/oidc/callback`.
2. Fill in the section `oidc` of `config.yaml` (see `config.yaml_sample`), set `enabled: true` and restart the server.

What happens at the first login of a person:

- **An account has the same e-mail address** and the provider says the address is verified: the web app asks once for
  that account's LibreCellar password and connects the two. The password is needed because users enter their address
  themselves; otherwise somebody could enter yours and receive your login.
- **No such account:** a new one is created, but blocked. An admin enables it on the *Users* page, where new accounts
  are listed under *Waiting for approval*.

New accounts have no password. Their users can set one in their profile, for example for the Android app. There, a
connected login can also be disconnected, as long as a password remains. Admin rights are never taken from the provider.

### API keys

For scripts and other programs, users create API keys in their profile (or with `POST /api/me/api-keys`): read-only or
read and write, with an optional expiry date. The key is shown once; the server keeps only a hash.

```bash
curl -H "Authorization: Bearer lck_..." https://cellar.example.com/api/wines
```

Keys reach the cellar data (wines, racks, merchants, grapes, pictures), `GET /api/me` and `GET /api/collections`, but
never sharing, account settings, other keys or the user administration. They stop working when the user is disabled or
an admin resets the password.

## Collections and sharing

Wines, cellar locations (grid), merchants and pictures belong to one user's collection. A user can share their
whole collection with other users, read-only or read/write.

Typical household setup: Alice shares her collection read/write with Bob. If Bob has no entries of his own yet,
Alice's collection automatically becomes the place his new entries go to; otherwise he picks it in the app settings
(or on the web app's Sharing page). From then on Bob works on the shared collection as if it were his own.

- **Merged view:** list endpoints return the own collection merged with all collections shared with the user, so
  clients need no collection switching. Each entry carries `owner` and `access` (`owner` / `write` / `read`).
- **New entries:** a wine placed in a rack joins the rack's collection; everything else goes to the user's default
  collection (own unless changed). `?owner=<username>` overrides this explicitly.
- **Edits/deletes** stay in the entry's collection: allowed with write access, `403` when read-only.

Management:

- Web app: Sharing page (invite with username autocomplete, change/revoke access, choose the default collection for
  new entries, leave collections shared with you)
- API: `GET /api/shares`, `PUT /api/shares/{username}` with `{"permission": "read" | "write"}`, `DELETE /api/shares/{username}`,
  `GET /api/users/search?q=<prefix>` (usernames only), `GET /api/collections`, `PUT /api/me/default-collection`

Each user can also choose a default rack, the one the cellar opens with in the web app and the Android app: the
star on a rack in the cellar, the Profile page (web) or the app settings, or `PUT /api/me/default-location`.

## Versions

`GET /api/health` reports the server's release `version` and its `api_version`. The Android app works only with a
server of exactly the API level it was built for; on any mismatch it says whether to upgrade the server or the app
and stays read-only. Run both at their latest versions. Developers: bump `API_VERSION` (`backend/__init__.py`) with
every API change the app relies on, together with the app's `REQUIRED_SERVER_API_VERSION`.

## Database migrations (Alembic)

The schema is versioned with Alembic (`migrations/`). The server upgrades the database automatically on startup,
using `alembic.ini` if present and `alembic.ini_sample` otherwise. To run Alembic by hand, copy the sample once:

```bash
cp alembic.ini_sample alembic.ini
uv run alembic upgrade head        # apply migrations
uv run alembic revision --autogenerate -m "describe change"   # after changing backend/models.py
uv run alembic check               # verify models and migrations agree
```

## Tests

```bash
uv run pytest                                   # backend
cd frontend && npm run type-check && npm run test:unit   # web app
```

Before every commit, prek runs ruff, pydoclint, ty and a check that the version in `pyproject.toml`,
`backend/__init__.py` and `uv.lock` is the same (`.pre-commit-config.yaml`). Install the Git hook once with
`uv run prek install`; run all checks by hand with `uv run prek run --all-files`.

## License

LibreCellar Server is free software, licensed under the
[GNU Affero General Public License v3.0 or later](LICENSE).
