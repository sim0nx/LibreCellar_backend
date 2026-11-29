# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LibreCellar server backend: database models, authentication, access rules and API routers."""

# Release version of the server; keep equal to `version` in pyproject.toml (a test checks it)
__version__ = '1.3.0'

# API level the apps check: the Android app works only with a server of exactly this level.
# Bump it with every API change the app relies on, and set the app's REQUIRED_SERVER_API_VERSION
# (org.librecellar.data.api.ServerVersion.kt) to the same value in the same release.
API_VERSION = 1
