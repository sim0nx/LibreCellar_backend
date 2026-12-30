# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""LibreCellar server: the FastAPI application with the collection API and the web app."""

import os
import re
import secrets
import time
import uuid
from collections.abc import AsyncGenerator
from collections.abc import Set as AbstractSet
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, override

from fastapi import (
  Depends,
  FastAPI,
  File,
  HTTPException,
  Query,
  Response,
  UploadFile,
  status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from backend import API_VERSION, __version__
from backend.access import (
  OWNER,
  Access,
  access_map,
  default_owner,
  permission_on,
  require_access,
  resolve_owner,
)
from backend.api_keys import router as api_keys_router
from backend.auth import authenticate, authenticate_data
from backend.auth import router as auth_router
from backend.config import (
  CORS_ALLOW_CREDENTIALS,
  CORS_ALLOW_ORIGINS,
  FRONTEND_DIST,
  IMAGE_DIR,
  MAX_UPLOAD_BYTES,
)
from backend.database import get_db, run_migrations
from backend.grapes import router as grapes_router
from backend.models import (
  AssignSlotRequest,
  CellarLocation,
  CellarLocationModel,
  CellarLocationOut,
  Collection,
  CollectionShareModel,
  DecrementInventoryResponse,
  ImageModel,
  ImageUploadResponse,
  InventoryChangeResponse,
  Share,
  SharePermission,
  ShareUpdate,
  Supplier,
  SupplierModel,
  SupplierOut,
  UserModel,
  Wine,
  WineModel,
  WineOut,
)
from backend.oidc import add_login_cookie
from backend.sso import router as sso_router
from backend.users import admin_router, profile_router


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
  """Apply pending database migrations on startup (unless LIBRECELLAR_AUTO_MIGRATE=0).

  Args:
    _app: The application (not used).

  Yields:
    Nothing; the application runs while suspended here.
  """
  if os.getenv('LIBRECELLAR_AUTO_MIGRATE', '1') != '0':
    run_migrations()
  yield


# ==============================================================================
# 4. FastAPI Setup & Authentication
# ==============================================================================
class LibreCellarApp(FastAPI):
  """The application; its API description leaves out what only concerns developers of the server."""

  @override
  def openapi(self) -> dict[str, Any]:
    """The OpenAPI description, without the `Args`, `Returns`, ... sections of the docstrings.

    Returns:
      The OpenAPI schema.
    """
    schema = super().openapi()
    _drop_docstring_sections(schema)
    return schema


def _drop_docstring_sections(node: object) -> None:
  if isinstance(node, list):
    for item in node:
      _drop_docstring_sections(item)
  if isinstance(node, dict):
    for key, value in node.items():
      if key == 'description' and isinstance(value, str):
        node[key] = DOCSTRING_SECTIONS.sub('', value)
      else:
        _drop_docstring_sections(value)


DOCSTRING_SECTIONS = re.compile(r'\n+(Args|Returns|Raises|Yields|Attributes):\n.*', re.DOTALL)

app = LibreCellarApp(
  title='LibreCellar API',
  version=__version__,
  description='Backend API for the LibreCellar Android and web apps',
  lifespan=lifespan,
)

# Cross-origin browser access only for the origins listed in config.yaml (none by default)
if CORS_ALLOW_ORIGINS:
  app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ALLOW_ORIGINS,
    allow_credentials=CORS_ALLOW_CREDENTIALS,
    allow_methods=['*'],
    allow_headers=['*'],
  )

add_login_cookie(app)

app.include_router(auth_router)
app.include_router(sso_router)
app.include_router(api_keys_router)
app.include_router(profile_router)
app.include_router(admin_router)
app.include_router(grapes_router)


OwnerQuery = Annotated[
  str | None,
  Query(
    description=(
      'Username of a collection owner. Lists: only that collection (default: own and all'
      " shared collections merged). Creates: create there (default: the rack's collection"
      " for wines placed in a rack, else the user's default collection)."
    ),
  ),
]

# Tables that belong to a collection and are served by the generic helpers below
type OwnedModel = WineModel | CellarLocationModel | SupplierModel


def generate_uuidv7() -> str:
  """Generates an RFC 9562-compliant time-ordered UUIDv7.

  Returns:
    The UUID as text.
  """
  timestamp_ms = int(time.time() * 1000)
  rand_a = secrets.randbits(12)
  rand_b = secrets.randbits(62)
  msb = ((timestamp_ms & 0xFFFFFFFFFFFF) << 16) | (0x7 << 12) | rand_a
  lsb = (0x2 << 62) | rand_b
  return str(uuid.UUID(int=(msb << 64) | lsb))


def _check_location(db: Session, owner_id: int, location_id: str | None) -> None:
  """A wine may only be placed in a cellar location of the same collection.

  Args:
    db: Database session.
    owner_id: User id of the wine's collection.
    location_id: Id of the cellar rack; None is always fine.

  Raises:
    HTTPException: 404 if the rack does not exist or is in another collection.
  """
  if location_id is None:
    return
  loc = db.get(CellarLocationModel, location_id)
  if loc is None or loc.owner_id != owner_id:
    raise HTTPException(status_code=404, detail='Rack/location not found')


def _target_owner(db: Session, user: UserModel, owner: str | None, location_id: str | None = None) -> UserModel:
  """Collection a new entry is created in.

  An explicit `owner` wins; otherwise a wine placed in a rack goes to the rack's collection,
  and everything else goes to the user's default collection (their own unless changed).

  Args:
    db: Database session.
    user: The authenticated user.
    owner: Username given in the request, if any.
    location_id: Rack a new wine is placed in, if any.

  Returns:
    The owner of that collection.

  Raises:
    HTTPException: 404 if `owner` is unknown or not visible, 403 if their collection is read-only.
  """
  if owner not in {None, ''}:
    return resolve_owner(db, user, owner, write=True)
  if location_id is not None:
    loc = db.get(CellarLocationModel, location_id)
    if loc is not None and permission_on(db, user, loc.owner_id) in (
      OWNER,
      'write',
    ):
      loc_owner = db.get(UserModel, loc.owner_id)
      if loc_owner is not None:
        return loc_owner
  return default_owner(db, user)


def _out[S: BaseModel](schema: type[S], row: OwnedModel, amap: dict[int, Access]) -> S:
  """Serialize a row together with its collection owner and the caller's access level.

  Args:
    schema: Schema of the returned entry.
    row: The entry.
    amap: Collections the user can see, see `access_map`.

  Returns:
    The entry as sent to the client.
  """
  access = amap[row.owner_id]
  data = {c.key: getattr(row, c.key) for c in row.__table__.columns}
  return schema.model_validate({**data, 'owner': access.owner, 'access': access.permission})


def _list[M: (WineModel, CellarLocationModel, SupplierModel), S: BaseModel](
  db: Session,
  user: UserModel,
  model: type[M],
  schema: type[S],
  *,
  owner: str | None,
  page: int,
  limit: int,
) -> list[S]:
  """One page of the merged view over all collections visible to `user` (or just `owner`'s).

  Args:
    db: Database session.
    user: The authenticated user.
    model: Table of the entries.
    schema: Schema of the returned entries.
    owner: Username of the only collection wanted, or None for all.
    page: Page number, from 1.
    limit: Entries per page.

  Returns:
    The entries of the page, ordered by id.
  """
  amap = access_map(db, user)
  owner_ids = list(amap)
  if owner not in {None, ''}:
    owner_ids = [resolve_owner(db, user, owner, write=False).id]
  rows = db.scalars(select(model).where(model.owner_id.in_(owner_ids)).order_by(model.id).offset((page - 1) * limit).limit(limit)).all()
  return [_out(schema, r, amap) for r in rows]


def _upsert[M: (WineModel, CellarLocationModel, SupplierModel)](
  db: Session,
  user: UserModel,
  model: type[M],
  payload: Wine | CellarLocation | Supplier,
  owner: UserModel,
) -> M:
  """POST semantics shared by wines, locations and merchants: create, or update if the id exists.

  Args:
    db: Database session.
    user: The authenticated user.
    model: Table of the entry.
    payload: The entry as sent by the client.
    owner: Owner of the collection a new entry goes to; an existing one stays where it is.

  Returns:
    The new or changed row, not committed yet.

  Raises:
    HTTPException: 409 if the id exists in a collection the user cannot see, 403 if it is in a read-only one.
  """
  existing = db.get(model, payload.id)
  if existing:
    # Updates stay in the object's collection
    perm = permission_on(db, user, existing.owner_id)
    if perm is None:
      raise HTTPException(status_code=409, detail='Id already used in another collection')
    if perm == 'read':
      raise HTTPException(status_code=403, detail='Read-only access to this collection')
    for k, v in payload.model_dump(exclude={'id'}).items():
      setattr(existing, k, v)
    row = existing
  else:
    row = model(**payload.model_dump(), owner_id=owner.id)
    db.add(row)
  db.flush()
  return row


def _get_owned[M: (WineModel, CellarLocationModel, SupplierModel)](
  db: Session,
  model: type[M],
  id: str,
  user: UserModel,
  *,
  write: bool,
  not_found: str,
) -> M:
  """The row `id` of `model`, if `user` may see it (and change it, with `write`).

  Args:
    db: Database session.
    model: Table of the entry.
    id: Primary key of the row.
    user: The user making the request.
    write: Whether the user needs write access.
    not_found: Error message when the row is missing or not visible.

  Returns:
    The row.

  Raises:
    HTTPException: 404 if missing or not visible, 403 if read-only and `write` is set.
  """
  row = db.get(model, id)
  if not row:
    raise HTTPException(status_code=404, detail=not_found)
  require_access(db, user, row.owner_id, write=write, not_found=not_found)
  return row


# A wine's pictures: the front (photo_url) and the optional back label
PHOTO_FIELDS = ('photo_url', 'photo_back_url')


def _photos(wine: WineModel | None) -> set[str]:
  return {getattr(wine, f) for f in PHOTO_FIELDS if wine and getattr(wine, f)}


def _adopt_image(db: Session, user: UserModel, wine: WineModel) -> None:
  """Move pictures into the wine's collection so everyone who sees the wine sees them.

  Pictures in collections the user may not change stay where they are.

  Args:
    db: Database session.
    user: The authenticated user.
    wine: The wine, already in its collection.
  """
  for filename in _photos(wine):
    image = db.get(ImageModel, filename)
    if image is None or image.owner_id == wine.owner_id:
      continue
    if permission_on(db, user, image.owner_id) not in (OWNER, 'write'):
      continue
    src = IMAGE_DIR / str(image.owner_id) / image.filename
    dest_dir = IMAGE_DIR / str(wine.owner_id)
    if src.is_file():
      dest_dir.mkdir(parents=True, exist_ok=True)
      src.rename(dest_dir / image.filename)
    image.owner_id = wine.owner_id


def _drop_image_if_unused(db: Session, filename: str | None) -> None:
  """Delete an uploaded picture if no wine refers to it any more; the caller commits.

  Args:
    db: Database session.
    filename: File name of the picture, if any.
  """
  if filename is None:
    return
  image = db.get(ImageModel, filename)
  if image is None:
    return
  db.flush()
  in_use = select(WineModel.id).where((WineModel.photo_url == filename) | (WineModel.photo_back_url == filename))
  if db.scalar(in_use.limit(1)) is not None:
    return
  (IMAGE_DIR / str(image.owner_id) / image.filename).unlink(missing_ok=True)
  db.delete(image)


def _clear_slot(wine: WineModel, *, keep_location: bool = False) -> None:
  if not keep_location:
    wine.location_id = None
  wine.slot_row = wine.slot_column = wine.slot_label = None


def _clear_missing_slots(db: Session, rack: CellarLocationModel) -> None:
  # Bottles in slots that no longer exist after shrinking stay in the rack, without a slot
  for wine in db.scalars(select(WineModel).where(WineModel.location_id == rack.id)):
    if (wine.slot_row is not None and wine.slot_row >= rack.rows) or (wine.slot_column is not None and wine.slot_column >= rack.columns):
      _clear_slot(wine, keep_location=True)


def _save_wine(db: Session, user: UserModel, wine: WineModel, old_photos: AbstractSet[str] = frozenset()) -> WineOut:
  _adopt_image(db, user, wine)
  # Pictures that were replaced or removed
  for filename in old_photos - _photos(wine):
    _drop_image_if_unused(db, filename)
  db.commit()
  db.refresh(wine)
  return _out(WineOut, wine, access_map(db, user))


def _save[S: BaseModel](db: Session, user: UserModel, row: OwnedModel, schema: type[S]) -> S:
  db.commit()
  db.refresh(row)
  return _out(schema, row, access_map(db, user))


# ==============================================================================
# 5. Full Endpoint Implementation (100% Android Coverage with Pagination)
# ==============================================================================


# --- System Health ---
@app.get('/api/health')
def health() -> dict[str, str | int]:
  """Liveness check and server version; needs no login.

  The Android app compares `api_version` with the level it was built for and stays read-only
  on any mismatch.

  Returns:
    Status and versions.
  """
  return {'status': 'ok', 'app': 'LibreCellar Server', 'version': __version__, 'api_version': API_VERSION}


# --- Collections ---
@app.get('/api/collections')
def get_collections(user: Annotated[UserModel, Depends(authenticate_data)], db: Annotated[Session, Depends(get_db)]) -> list[Collection]:
  """The own collection and all collections shared with the user, with the access level.

  Args:
    user: The authenticated user.
    db: Database session.

  Returns:
    The collections, the own one first.
  """
  rows = db.execute(
    select(UserModel.username, CollectionShareModel.permission)
    .join(CollectionShareModel, CollectionShareModel.owner_id == UserModel.id)
    .where(CollectionShareModel.grantee_id == user.id)
    .order_by(UserModel.username)
  ).all()
  return [Collection(owner=user.username, permission=OWNER)] + [Collection(owner=name, permission=perm.value) for name, perm in rows]


# --- User Directory (username autocomplete) ---
@app.get('/api/users/search')
def search_users(
  q: Annotated[str, Query(min_length=1, description='Username prefix')],
  user: Annotated[UserModel, Depends(authenticate)],
  db: Annotated[Session, Depends(get_db)],
  limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[str]:
  """Returns only usernames, for autocompletion when sharing a collection.

  Args:
    q: Beginning of the username, in any capitals.
    user: The authenticated user.
    db: Database session.
    limit: Most usernames to return.

  Returns:
    Matching usernames in alphabetical order, without the own one and disabled accounts.
  """
  escaped = q.lower().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
  return list(
    db.scalars(
      select(UserModel.username)
      .where(
        func.lower(UserModel.username).like(f'{escaped}%', escape='\\'),
        UserModel.id != user.id,
        UserModel.is_active.is_(True),
      )
      .order_by(UserModel.username)
      .limit(limit)
    )
  )


# --- Collection Sharing ---
def _share_out(share: CollectionShareModel, username: str) -> Share:
  return Share(username=username, permission=share.permission, created_at=share.created_at)


@app.get('/api/shares')
def get_shares(user: Annotated[UserModel, Depends(authenticate)], db: Annotated[Session, Depends(get_db)]) -> list[Share]:
  """Users the authenticated user has granted access to their collection.

  Args:
    user: The authenticated user.
    db: Database session.

  Returns:
    The shares, by username.
  """
  rows = db.execute(
    select(CollectionShareModel, UserModel.username)
    .join(UserModel, CollectionShareModel.grantee_id == UserModel.id)
    .where(CollectionShareModel.owner_id == user.id)
    .order_by(UserModel.username)
  ).all()
  return [_share_out(share, name) for share, name in rows]


@app.put('/api/shares/{username}')
def put_share(
  username: str,
  req: ShareUpdate,
  user: Annotated[UserModel, Depends(authenticate)],
  db: Annotated[Session, Depends(get_db)],
) -> Share:
  """Invite `username` to the collection, or change their permission.

  Args:
    username: The user who gets access.
    req: The permission to grant.
    user: The authenticated user.
    db: Database session.

  Returns:
    The new or changed share.
  """
  grantee = db.scalar(select(UserModel).where(UserModel.username == username, UserModel.is_active.is_(True)))
  if grantee is None:
    raise HTTPException(status_code=404, detail='User not found')
  if grantee.id == user.id:
    raise HTTPException(status_code=400, detail='Cannot share with yourself')
  share = db.scalar(
    select(CollectionShareModel).where(
      CollectionShareModel.owner_id == user.id,
      CollectionShareModel.grantee_id == grantee.id,
    )
  )
  if share is None:
    share = CollectionShareModel(owner_id=user.id, grantee_id=grantee.id)
    db.add(share)
  share.permission = req.permission
  # A user without any data of their own most likely joins a household: let their new
  # entries go to the shared collection right away (they can change this later)
  if req.permission == SharePermission.WRITE and grantee.default_owner_id is None and not _has_entries(db, grantee.id):
    grantee.default_owner_id = user.id
  db.commit()
  db.refresh(share)
  return _share_out(share, grantee.username)


def _has_entries(db: Session, owner_id: int) -> bool:
  return any(db.scalar(select(model.id).where(model.owner_id == owner_id).limit(1)) is not None for model in (WineModel, CellarLocationModel, SupplierModel))


def _delete_share(db: Session, owner_id: int, grantee_id: int) -> Response:
  share = db.scalar(
    select(CollectionShareModel).where(
      CollectionShareModel.owner_id == owner_id,
      CollectionShareModel.grantee_id == grantee_id,
    )
  )
  if share is None:
    raise HTTPException(status_code=404, detail='Share not found')
  db.delete(share)
  db.commit()
  return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.delete('/api/shares/{username}', status_code=204)
def delete_share(
  username: str,
  user: Annotated[UserModel, Depends(authenticate)],
  db: Annotated[Session, Depends(get_db)],
) -> Response:
  """Revoke the access `username` has to the authenticated user's collection.

  Args:
    username: The user who loses access.
    user: The authenticated user.
    db: Database session.

  Returns:
    An empty response.
  """
  grantee = db.scalar(select(UserModel).where(UserModel.username == username))
  if grantee is None:
    raise HTTPException(status_code=404, detail='Share not found')
  return _delete_share(db, owner_id=user.id, grantee_id=grantee.id)


@app.delete('/api/collections/{owner}', status_code=204)
def leave_collection(
  owner: str,
  user: Annotated[UserModel, Depends(authenticate)],
  db: Annotated[Session, Depends(get_db)],
) -> Response:
  """Give up access to a collection someone else shared with the authenticated user.

  Args:
    owner: Username of the collection's owner.
    user: The authenticated user.
    db: Database session.

  Returns:
    An empty response.
  """
  owner_user = db.scalar(select(UserModel).where(UserModel.username == owner))
  if owner_user is None:
    raise HTTPException(status_code=404, detail='Share not found')
  return _delete_share(db, owner_id=owner_user.id, grantee_id=user.id)


# --- Wines API ---
@app.get('/api/wines')
def get_wines(
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
  page: Annotated[int, Query(ge=1, description='Page number (1-indexed)')] = 1,
  limit: Annotated[int, Query(ge=1, le=100, description='Items per page (default 20)')] = 20,
  owner: OwnerQuery = None,
) -> list[WineOut]:
  """One page of wines from all visible collections (or only `owner`'s).

  Args:
    user: The authenticated user.
    db: Database session.
    page: Page number, from 1.
    limit: Entries per page.
    owner: Username of the owner whose collection to look in; None for all visible collections.

  Returns:
    The wines of the page.
  """
  return _list(db, user, WineModel, WineOut, owner=owner, page=page, limit=limit)


@app.get('/api/wines/{id}')
def get_wine(id: str, user: Annotated[UserModel, Depends(authenticate_data)], db: Annotated[Session, Depends(get_db)]) -> WineOut:
  """A single wine.

  Args:
    id: Id of the wine.
    user: The authenticated user.
    db: Database session.

  Returns:
    The wine.
  """
  wine = _get_owned(db, WineModel, id, user, write=False, not_found='Wine not found')
  return _out(WineOut, wine, access_map(db, user))


@app.get('/api/wines/barcode/{barcode}')
def get_wine_by_barcode(
  barcode: str,
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
  owner: OwnerQuery = None,
) -> WineOut:
  """A wine with this barcode, preferring the user's own bottle.

  Args:
    barcode: The barcode.
    user: The authenticated user.
    db: Database session.
    owner: Username of the owner whose collection to look in; None for all visible collections.

  Returns:
    The wine; among several own (or several shared) ones, the one with the lowest id.
  """
  amap = access_map(db, user)
  owner_ids = list(amap)
  if owner not in {None, ''}:
    owner_ids = [resolve_owner(db, user, owner, write=False).id]
  wine = db.scalar(
    select(WineModel)
    .where(WineModel.barcode == barcode, WineModel.owner_id.in_(owner_ids))
    # Prefer the user's own bottle
    .order_by(WineModel.owner_id != user.id, WineModel.id)
    .limit(1)
  )
  if not wine:
    raise HTTPException(status_code=404, detail='Wine with specified barcode not found')
  return _out(WineOut, wine, amap)


@app.post('/api/wines', status_code=201)
def create_wine(
  wine: Wine,
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
  owner: OwnerQuery = None,
) -> WineOut:
  """Create a wine, or update it if its id already exists.

  Args:
    wine: The wine; an existing one with its id is overwritten and stays in its collection.
    user: The authenticated user.
    db: Database session.
    owner: Username of the owner whose collection a new entry goes to; None for the default, see `_target_owner`.

  Returns:
    The saved wine.
  """
  target = _target_owner(db, user, owner, wine.location_id)
  old_photos = _photos(db.get(WineModel, wine.id))
  row = _upsert(db, user, WineModel, wine, target)
  _check_location(db, row.owner_id, row.location_id)
  return _save_wine(db, user, row, old_photos)


@app.put('/api/wines/{id}')
def update_wine(
  id: str,
  wine: Wine,
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
) -> WineOut:
  """Replace a wine's details; it stays in its collection.

  Args:
    id: Id of the wine.
    wine: Its new details; the id in them is ignored.
    user: The authenticated user.
    db: Database session.

  Returns:
    The changed wine.
  """
  existing = _get_owned(db, WineModel, id, user, write=True, not_found='Wine not found')
  _check_location(db, existing.owner_id, wine.location_id)
  old_photos = _photos(existing)
  for key, val in wine.model_dump(exclude={'id'}).items():
    setattr(existing, key, val)
  return _save_wine(db, user, existing, old_photos)


@app.delete('/api/wines/{id}', status_code=204)
def delete_wine(id: str, user: Annotated[UserModel, Depends(authenticate_data)], db: Annotated[Session, Depends(get_db)]) -> Response:
  """Delete a wine and its pictures, unless another wine uses them.

  Args:
    id: Id of the wine.
    user: The authenticated user.
    db: Database session.

  Returns:
    An empty response.
  """
  existing = _get_owned(db, WineModel, id, user, write=True, not_found='Wine not found')
  photos = _photos(existing)
  db.delete(existing)
  for filename in photos:
    _drop_image_if_unused(db, filename)
  db.commit()
  return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post('/api/wines/{wine_id}/decrement')
def decrement_inventory(
  wine_id: str,
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
) -> DecrementInventoryResponse:
  """Take one bottle, if there is one; without bottles the wine leaves its rack.

  Args:
    wine_id: Id of the wine.
    user: The authenticated user.
    db: Database session.

  Returns:
    The stock before and after.
  """
  wine = _get_owned(db, WineModel, wine_id, user, write=True, not_found='Wine not found')
  prev_qty = wine.quantity
  wine.quantity = max(0, prev_qty - 1)
  if wine.quantity == 0:
    # The last bottle is gone, so its rack slot is free again
    _clear_slot(wine)
  db.commit()
  return DecrementInventoryResponse(
    wine_id=wine_id,
    previous_quantity=prev_qty,
    remaining_quantity=wine.quantity,
    message='Stock quantity decremented',
  )


@app.post('/api/wines/{wine_id}/increment')
def increment_inventory(
  wine_id: str,
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
) -> InventoryChangeResponse:
  """Add one bottle.

  Args:
    wine_id: Id of the wine.
    user: The authenticated user.
    db: Database session.

  Returns:
    The stock before and after.
  """
  wine = _get_owned(db, WineModel, wine_id, user, write=True, not_found='Wine not found')
  prev_qty = wine.quantity
  wine.quantity = prev_qty + 1
  db.commit()
  return InventoryChangeResponse(
    wine_id=wine_id,
    previous_quantity=prev_qty,
    remaining_quantity=wine.quantity,
    message='Stock quantity incremented',
  )


# --- Cellar Locations & Racks API ---
@app.get('/api/cellar/locations')
def get_locations(
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
  page: Annotated[int, Query(ge=1, description='Page number (1-indexed)')] = 1,
  limit: Annotated[int, Query(ge=1, le=100, description='Items per page (default 20)')] = 20,
  owner: OwnerQuery = None,
) -> list[CellarLocationOut]:
  """One page of cellar racks from all visible collections (or only `owner`'s).

  Args:
    user: The authenticated user.
    db: Database session.
    page: Page number, from 1.
    limit: Entries per page.
    owner: Username of the owner whose collection to look in; None for all visible collections.

  Returns:
    The racks of the page.
  """
  return _list(db, user, CellarLocationModel, CellarLocationOut, owner=owner, page=page, limit=limit)


@app.get('/api/cellar/locations/{id}')
def get_location_by_id(id: str, user: Annotated[UserModel, Depends(authenticate_data)], db: Annotated[Session, Depends(get_db)]) -> CellarLocationOut:
  """A single cellar rack.

  Args:
    id: Id of the rack.
    user: The authenticated user.
    db: Database session.

  Returns:
    The rack.
  """
  loc = _get_owned(
    db,
    CellarLocationModel,
    id,
    user,
    write=False,
    not_found='Rack/location not found',
  )
  return _out(CellarLocationOut, loc, access_map(db, user))


@app.post('/api/cellar/locations', status_code=201)
def create_location(
  loc: CellarLocation,
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
  owner: OwnerQuery = None,
) -> CellarLocationOut:
  """Create a cellar rack, or update it if its id already exists.

  When updating, bottles in slots that no longer exist lose their slot.

  Args:
    loc: The rack; an existing one with its id is overwritten and stays in its collection.
    user: The authenticated user.
    db: Database session.
    owner: Username of the owner whose collection a new entry goes to; None for the default, see `_target_owner`.

  Returns:
    The saved rack.
  """
  row = _upsert(db, user, CellarLocationModel, loc, _target_owner(db, user, owner))
  _clear_missing_slots(db, row)
  return _save(db, user, row, CellarLocationOut)


@app.put('/api/cellar/locations/{id}')
def update_location(
  id: str,
  loc: CellarLocation,
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
) -> CellarLocationOut:
  """Replace a cellar rack's details; bottles in slots that no longer exist lose their slot.

  Args:
    id: Id of the rack.
    loc: Its new details; the id in them is ignored.
    user: The authenticated user.
    db: Database session.

  Returns:
    The changed rack.
  """
  existing = _get_owned(
    db,
    CellarLocationModel,
    id,
    user,
    write=True,
    not_found='Rack/location not found',
  )
  for key, val in loc.model_dump(exclude={'id'}).items():
    setattr(existing, key, val)
  _clear_missing_slots(db, existing)
  return _save(db, user, existing, CellarLocationOut)


@app.delete('/api/cellar/locations/{id}', status_code=204)
def delete_location(id: str, user: Annotated[UserModel, Depends(authenticate_data)], db: Annotated[Session, Depends(get_db)]) -> Response:
  """Delete a cellar rack; its bottles stay, without a rack.

  Args:
    id: Id of the rack.
    user: The authenticated user.
    db: Database session.

  Returns:
    An empty response.
  """
  existing = _get_owned(
    db,
    CellarLocationModel,
    id,
    user,
    write=True,
    not_found='Rack/location not found',
  )
  for wine in db.scalars(select(WineModel).where(WineModel.location_id == id)):
    _clear_slot(wine)
  # Nobody keeps a deleted rack as their default
  db.execute(update(UserModel).where(UserModel.default_location_id == id).values(default_location_id=None))
  db.delete(existing)
  db.commit()
  return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post('/api/cellar/locations/{id}/assign-slot')
def assign_slot(
  id: str,
  req: AssignSlotRequest,
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
) -> WineOut:
  """Place a wine in a rack slot, or take it out of its rack.

  To place it, the body's `location_id` must be the rack `id` in the URL. With
  `location_id: null` the wine leaves its rack; the URL may then name any rack (clients send
  the old rack or `unassigned`).

  Args:
    id: Id of the rack; ignored when the wine leaves its rack.
    req: The wine and its new place.
    user: The authenticated user.
    db: Database session.

  Returns:
    The changed wine.
  """
  if req.location_id is not None and req.location_id != id:
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail='location_id does not match the rack in the URL')
  wine = _get_owned(db, WineModel, req.wine_id, user, write=True, not_found='Wine not found')
  _check_location(db, wine.owner_id, req.location_id)
  if req.location_id is None:
    _clear_slot(wine)
    return _save_wine(db, user, wine)
  wine.location_id = req.location_id
  wine.slot_row = req.slot_row
  wine.slot_column = req.slot_column
  if req.slot_row is not None and req.slot_column is not None:
    wine.slot_label = f'Row {req.slot_row + 1}, Slot {req.slot_column + 1}'
  else:
    wine.slot_label = None
  return _save_wine(db, user, wine)


# --- Merchants & Suppliers API ---
@app.get('/api/suppliers')
def get_suppliers(
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
  page: Annotated[int, Query(ge=1, description='Page number (1-indexed)')] = 1,
  limit: Annotated[int, Query(ge=1, le=100, description='Items per page (default 20)')] = 20,
  owner: OwnerQuery = None,
) -> list[SupplierOut]:
  """One page of merchants from all visible collections (or only `owner`'s).

  Args:
    user: The authenticated user.
    db: Database session.
    page: Page number, from 1.
    limit: Entries per page.
    owner: Username of the owner whose collection to look in; None for all visible collections.

  Returns:
    The merchants of the page.
  """
  return _list(db, user, SupplierModel, SupplierOut, owner=owner, page=page, limit=limit)


@app.get('/api/suppliers/{id}')
def get_supplier_by_id(id: str, user: Annotated[UserModel, Depends(authenticate_data)], db: Annotated[Session, Depends(get_db)]) -> SupplierOut:
  """A single merchant.

  Args:
    id: Id of the merchant.
    user: The authenticated user.
    db: Database session.

  Returns:
    The merchant.
  """
  sup = _get_owned(db, SupplierModel, id, user, write=False, not_found='Merchant not found')
  return _out(SupplierOut, sup, access_map(db, user))


@app.post('/api/suppliers', status_code=201)
def create_supplier(
  sup: Supplier,
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
  owner: OwnerQuery = None,
) -> SupplierOut:
  """Create a merchant, or update it if its id already exists.

  Args:
    sup: The merchant; an existing one with its id is overwritten and stays in its collection.
    user: The authenticated user.
    db: Database session.
    owner: Username of the owner whose collection a new entry goes to; None for the default, see `_target_owner`.

  Returns:
    The saved merchant.
  """
  if sup.date_added is None:
    # The server's local date, as before
    sup.date_added = datetime.now().astimezone().date().isoformat()
  row = _upsert(db, user, SupplierModel, sup, _target_owner(db, user, owner))
  return _save(db, user, row, SupplierOut)


@app.put('/api/suppliers/{id}')
def update_supplier(
  id: str,
  sup: Supplier,
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
) -> SupplierOut:
  """Replace a merchant's details.

  Args:
    id: Id of the merchant.
    sup: Its new details; the id in them is ignored.
    user: The authenticated user.
    db: Database session.

  Returns:
    The changed merchant.
  """
  existing = _get_owned(db, SupplierModel, id, user, write=True, not_found='Merchant not found')
  for key, val in sup.model_dump(exclude={'id'}).items():
    setattr(existing, key, val)
  return _save(db, user, existing, SupplierOut)


@app.delete('/api/suppliers/{id}', status_code=204)
def delete_supplier(id: str, user: Annotated[UserModel, Depends(authenticate_data)], db: Annotated[Session, Depends(get_db)]) -> Response:
  """Delete a merchant.

  Args:
    id: Id of the merchant.
    user: The authenticated user.
    db: Database session.

  Returns:
    An empty response.
  """
  existing = _get_owned(db, SupplierModel, id, user, write=True, not_found='Merchant not found')
  db.delete(existing)
  db.commit()
  return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- Bottle Pictures API ---
ALLOWED_IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp', '.heic'}


@app.post('/api/images/upload')
async def upload_image(
  file: Annotated[UploadFile, File()],
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
  owner: OwnerQuery = None,
) -> ImageUploadResponse:
  """Stores a bottle picture.

  The picture goes to the owner's subfolder of LIBRECELLAR_IMAGE_DIR, renamed to
  UUIDv7.<extension>. Only the filename is stored with the wine (`photo_url`).
  Pictures larger than 20 MB are rejected.

  Args:
    file: The picture.
    user: The authenticated user.
    db: Database session.
    owner: Username of the owner whose collection the picture goes to; None for the user's default collection.

  Returns:
    File name and address of the picture.
  """
  owner_user = _target_owner(db, user, owner)
  ext = Path(file.filename or '').suffix.lower() or '.jpg'
  if ext not in ALLOWED_IMAGE_EXTS:
    raise HTTPException(status_code=400, detail='Unsupported image type')
  data = await file.read(MAX_UPLOAD_BYTES + 1)
  if len(data) > MAX_UPLOAD_BYTES:
    raise HTTPException(
      status_code=413,
      detail=f'Picture larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB',
    )
  filename = f'{generate_uuidv7()}{ext}'
  owner_dir = IMAGE_DIR / str(owner_user.id)
  owner_dir.mkdir(parents=True, exist_ok=True)
  (owner_dir / filename).write_bytes(data)
  db.add(ImageModel(filename=filename, owner_id=owner_user.id))
  db.commit()
  return ImageUploadResponse(filename=filename, url=f'/api/images/{filename}')


@app.get('/api/images/{filename}')
def get_image(
  filename: str,
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
) -> FileResponse:
  """A bottle picture from a visible collection.

  Args:
    filename: File name of the picture.
    user: The authenticated user.
    db: Database session.

  Returns:
    The picture.
  """
  image = _get_image(db, filename, user, write=False)
  path = IMAGE_DIR / str(image.owner_id) / image.filename
  if not path.is_file():
    raise HTTPException(status_code=404, detail='Image not found')
  return FileResponse(path)


@app.delete('/api/images/{filename}', status_code=204)
def delete_image(
  filename: str,
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
) -> Response:
  """Delete a bottle picture.

  Args:
    filename: File name of the picture.
    user: The authenticated user.
    db: Database session.

  Returns:
    An empty response.
  """
  image = _get_image(db, filename, user, write=True)
  (IMAGE_DIR / str(image.owner_id) / image.filename).unlink(missing_ok=True)
  db.delete(image)
  db.commit()
  return Response(status_code=status.HTTP_204_NO_CONTENT)


def _get_image(db: Session, filename: str, user: UserModel, *, write: bool) -> ImageModel:
  image = db.scalar(select(ImageModel).where(ImageModel.filename == filename))
  if image is None:
    raise HTTPException(status_code=404, detail='Image not found')
  require_access(db, user, image.owner_id, write=write, not_found='Image not found')
  return image


# --- Web app (single-page app built into frontend/dist) ---
# Vite names everything under assets/ after its content, so a new build gets new names: those files
# may be cached for good. index.html (and the other, small files) must be fetched again every time,
# or browsers keep loading an old build after a deploy.
CACHE_FOREVER = {'Cache-Control': 'public, max-age=31536000, immutable'}
CACHE_REVALIDATE = {'Cache-Control': 'no-cache'}


@app.get('/{path:path}', include_in_schema=False)
def web_app(path: str) -> FileResponse:
  """Serves the built web app; unknown paths get index.html so client-side routes work.

  Args:
    path: Path of the URL, without the leading slash.

  Returns:
    The requested file, or index.html.
  """
  if path.startswith('api/') or not FRONTEND_DIST.is_dir():
    raise HTTPException(status_code=404, detail='Not found')
  candidate = (FRONTEND_DIST / path).resolve()
  if path and candidate.is_file() and candidate.is_relative_to(FRONTEND_DIST.resolve()):
    fingerprinted = candidate.is_relative_to((FRONTEND_DIST / 'assets').resolve())
    return FileResponse(candidate, headers=CACHE_FOREVER if fingerprinted else CACHE_REVALIDATE)
  return FileResponse(FRONTEND_DIST / 'index.html', headers=CACHE_REVALIDATE)


# ==============================================================================
# 6. Run Server
# ==============================================================================
# For development only: auto-reload on code changes. In production run the server with granian
# behind a reverse proxy (see README.md and contrib/librecellar.service).
if __name__ == '__main__':
  import uvicorn

  uvicorn.run('main:app', host='127.0.0.1', port=8000, reload=True)
