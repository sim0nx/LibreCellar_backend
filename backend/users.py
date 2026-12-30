# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""User profile (any user) and user administration (admins)."""

import shutil
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from backend.access import default_location, default_owner, require_access, resolve_owner
from backend.auth import authenticate, authenticate_data, confirm_identity, current_token, require_admin, revoke_sessions
from backend.config import IMAGE_DIR
from backend.database import get_db
from backend.models import (
  AccountDeletion,
  AdminUserUpdate,
  AdminUserView,
  ApiKeyModel,
  CellarLocationModel,
  CollectionShareModel,
  DefaultCollectionUpdate,
  DefaultLocationUpdate,
  GrapeModel,
  ImageModel,
  OidcIdentityModel,
  PasswordChange,
  PasswordReset,
  ProfileUpdate,
  SupplierModel,
  UserCreate,
  UserInfo,
  UserModel,
  UserSessionModel,
  UserStats,
  WineModel,
)
from backend.security import hash_password

profile_router = APIRouter(prefix='/api/me', tags=['profile'])
admin_router = APIRouter(prefix='/api/admin/users', tags=['admin'])


def _oidc_connected(db: Session, user: UserModel) -> bool:
  return db.scalar(select(OidcIdentityModel.id).where(OidcIdentityModel.user_id == user.id).limit(1)) is not None


def profile_of(db: Session, user: UserModel) -> UserInfo:
  """The profile of `user` as returned by the API.

  Args:
    db: Database session.
    user: The user.

  Returns:
    The user's profile, including their current default collection and default rack.
  """
  return UserInfo(
    username=user.username,
    is_admin=user.is_admin,
    default_collection=default_owner(db, user).username,
    default_location=default_location(db, user),
    first_name=user.first_name,
    last_name=user.last_name,
    email=user.email,
    has_password=user.password_hash is not None,
    oidc_connected=_oidc_connected(db, user),
    created_at=user.created_at,
    last_activity_at=user.last_activity_at,
  )


def delete_user_and_data(db: Session, user: UserModel) -> None:
  """Delete a user and everything that belongs to them: collection, pictures, shares, logins, API keys; commits.

  Args:
    db: Database session.
    user: The user to delete.
  """
  for model in (
    WineModel,
    CellarLocationModel,
    SupplierModel,
    ImageModel,
    GrapeModel,
  ):
    db.execute(delete(model).where(model.owner_id == user.id))
  db.execute(delete(CollectionShareModel).where((CollectionShareModel.owner_id == user.id) | (CollectionShareModel.grantee_id == user.id)))
  # SQLite may give the user's id to a later user, who must not inherit these
  for credential in (UserSessionModel, ApiKeyModel, OidcIdentityModel):
    db.execute(delete(credential).where(credential.user_id == user.id))
  db.execute(update(UserModel).where(UserModel.default_owner_id == user.id).values(default_owner_id=None))
  user_id = user.id
  db.delete(user)
  db.commit()
  shutil.rmtree(IMAGE_DIR / str(user_id), ignore_errors=True)


def _other_active_admins(db: Session, user: UserModel) -> int:
  return db.scalars(
    select(func.count())
    .select_from(UserModel)
    .where(
      UserModel.is_admin.is_(True),
      UserModel.is_active.is_(True),
      UserModel.id != user.id,
    )
  ).one()


def _require_other_admin(db: Session, user: UserModel, action: str) -> None:
  """Refuse a change that would leave no active admin.

  Args:
    db: Database session.
    user: The user about to change.
    action: What is about to happen, e.g. "delete", for the error message.

  Raises:
    HTTPException: 400 if `user` is the only active admin.
  """
  if user.is_admin and user.is_active and _other_active_admins(db, user) == 0:
    raise HTTPException(status_code=400, detail=f'Cannot {action} the last active administrator')


def _get_user(db: Session, username: str) -> UserModel:
  user = db.scalar(select(UserModel).where(UserModel.username == username))
  if user is None:
    raise HTTPException(status_code=404, detail='User not found')
  return user


def _stats(db: Session, user_id: int) -> UserStats:
  def count(model: type[WineModel | CellarLocationModel | SupplierModel]) -> int:
    return db.scalars(select(func.count()).select_from(model).where(model.owner_id == user_id)).one()

  bottles = db.scalar(select(func.coalesce(func.sum(WineModel.quantity), 0)).where(WineModel.owner_id == user_id))
  return UserStats(
    wines=count(WineModel),
    bottles=bottles or 0,
    racks=count(CellarLocationModel),
    merchants=count(SupplierModel),
  )


def _admin_view(db: Session, user: UserModel) -> AdminUserView:
  return AdminUserView(
    username=user.username,
    first_name=user.first_name,
    last_name=user.last_name,
    email=user.email,
    is_admin=user.is_admin,
    is_active=user.is_active,
    awaiting_approval=user.awaiting_approval,
    has_password=user.password_hash is not None,
    oidc_connected=_oidc_connected(db, user),
    created_at=user.created_at,
    last_activity_at=user.last_activity_at,
    stats=_stats(db, user.id),
  )


# --- Own profile ---
@profile_router.get('')
def get_me(user: Annotated[UserModel, Depends(authenticate_data)], db: Annotated[Session, Depends(get_db)]) -> UserInfo:
  """The own profile.

  Args:
    user: The authenticated user.
    db: Database session.

  Returns:
    The profile.
  """
  return profile_of(db, user)


@profile_router.put('')
def update_me(
  req: ProfileUpdate,
  user: Annotated[UserModel, Depends(authenticate)],
  db: Annotated[Session, Depends(get_db)],
) -> UserInfo:
  """Change the own name and e-mail address.

  Args:
    req: The new details.
    user: The authenticated user.
    db: Database session.

  Returns:
    The changed profile.
  """
  user.first_name = req.first_name or None
  user.last_name = req.last_name or None
  user.email = str(req.email) if req.email is not None else None
  db.commit()
  return profile_of(db, user)


@profile_router.put('/default-collection')
def set_default_collection(
  req: DefaultCollectionUpdate,
  user: Annotated[UserModel, Depends(authenticate)],
  db: Annotated[Session, Depends(get_db)],
) -> UserInfo:
  """Choose the collection new entries go to, e.g. a household collection shared read/write.

  Args:
    req: Owner of the collection; None for the own one.
    user: The authenticated user.
    db: Database session.

  Returns:
    The changed profile.
  """
  target = resolve_owner(db, user, req.owner, write=True)
  user.default_owner_id = None if target.id == user.id else target.id
  db.commit()
  return profile_of(db, user)


@profile_router.put('/default-location')
def set_default_location(
  req: DefaultLocationUpdate,
  user: Annotated[UserModel, Depends(authenticate)],
  db: Annotated[Session, Depends(get_db)],
) -> UserInfo:
  """Choose the cellar rack the apps show first (own or shared); `null` clears the choice.

  Args:
    req: Id of the rack; None for no default.
    user: The authenticated user.
    db: Database session.

  Returns:
    The changed profile.
  """
  if req.location_id is not None:
    rack = db.get(CellarLocationModel, req.location_id)
    if rack is None:
      raise HTTPException(status_code=404, detail='Rack/location not found')
    require_access(db, user, rack.owner_id, write=False, not_found='Rack/location not found')
  user.default_location_id = req.location_id
  db.commit()
  return profile_of(db, user)


@profile_router.put('/password', status_code=204)
def change_password(
  req: PasswordChange,
  request: Request,
  user: Annotated[UserModel, Depends(authenticate)],
  db: Annotated[Session, Depends(get_db)],
) -> Response:
  """Change the own password; requires the current one, or a recent login if there is none yet.

  Args:
    req: The current password, if there is one, and the new one.
    request: The current request.
    user: The authenticated user.
    db: Database session.

  Returns:
    An empty response.
  """
  confirm_identity(request, db, user, req.current_password, 'Current password is incorrect')
  user.password_hash = hash_password(req.new_password)
  # All other logins end, also those of the Android app; this one stays
  revoke_sessions(db, user.id, keep_token=current_token(request))
  db.commit()
  return Response(status_code=status.HTTP_204_NO_CONTENT)


@profile_router.delete('', status_code=204)
def delete_me(
  req: AccountDeletion,
  request: Request,
  user: Annotated[UserModel, Depends(authenticate)],
  db: Annotated[Session, Depends(get_db)],
) -> Response:
  """Delete the own account and everything related to it; requires the password, or a recent login if there is none.

  Args:
    req: The password, if the account has one.
    request: The current request.
    user: The authenticated user.
    db: Database session.

  Returns:
    An empty response.
  """
  confirm_identity(request, db, user, req.password, 'Password is incorrect')
  _require_other_admin(db, user, 'delete')
  delete_user_and_data(db, user)
  return Response(status_code=status.HTTP_204_NO_CONTENT)


@profile_router.delete('/oidc', status_code=204)
def disconnect_oidc(
  user: Annotated[UserModel, Depends(authenticate)],
  db: Annotated[Session, Depends(get_db)],
) -> Response:
  """Disconnect the login at the OIDC provider; not if it is the only way to log in.

  Args:
    user: The authenticated user.
    db: Database session.

  Returns:
    An empty response.
  """
  if user.password_hash is None:
    raise HTTPException(status_code=409, detail='Set a password first, or you could not log in any more')
  db.execute(delete(OidcIdentityModel).where(OidcIdentityModel.user_id == user.id))
  db.commit()
  return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- User administration ---
@admin_router.get('')
def list_users(_admin: Annotated[UserModel, Depends(require_admin)], db: Annotated[Session, Depends(get_db)]) -> list[AdminUserView]:
  """All users, with the size of their collections.

  Args:
    _admin: The admin making the request.
    db: Database session.

  Returns:
    The users, by username.
  """
  users = db.scalars(select(UserModel).order_by(UserModel.username)).all()
  return [_admin_view(db, u) for u in users]


@admin_router.post('', status_code=201)
def create_user(
  req: UserCreate,
  _admin: Annotated[UserModel, Depends(require_admin)],
  db: Annotated[Session, Depends(get_db)],
) -> AdminUserView:
  """Create a user.

  Args:
    req: The new user.
    _admin: The admin making the request.
    db: Database session.

  Returns:
    The new user.
  """
  if db.scalar(select(UserModel).where(UserModel.username == req.username)):
    raise HTTPException(status_code=409, detail='Username already exists')
  new_user = UserModel(
    username=req.username,
    password_hash=hash_password(req.password),
    is_admin=req.is_admin,
    first_name=req.first_name or None,
    last_name=req.last_name or None,
    email=str(req.email) if req.email is not None else None,
  )
  db.add(new_user)
  db.commit()
  return _admin_view(db, new_user)


@admin_router.get('/{username}')
def get_user(
  username: str,
  _admin: Annotated[UserModel, Depends(require_admin)],
  db: Annotated[Session, Depends(get_db)],
) -> AdminUserView:
  """A single user.

  Args:
    username: Username of the user.
    _admin: The admin making the request.
    db: Database session.

  Returns:
    The user.
  """
  return _admin_view(db, _get_user(db, username))


@admin_router.put('/{username}')
def update_user(
  username: str,
  req: AdminUserUpdate,
  _admin: Annotated[UserModel, Depends(require_admin)],
  db: Annotated[Session, Depends(get_db)],
) -> AdminUserView:
  """Change a user's profile, admin rights and active state; deactivating ends their logins.

  Args:
    username: Username of the user to change.
    req: The new details.
    _admin: The admin making the request.
    db: Database session.

  Returns:
    The changed user.
  """
  target = _get_user(db, username)
  if not req.is_admin or not req.is_active:
    _require_other_admin(db, target, 'demote or deactivate')
  target.first_name = req.first_name or None
  target.last_name = req.last_name or None
  target.email = str(req.email) if req.email is not None else None
  target.is_admin = req.is_admin
  if target.is_active and not req.is_active:
    revoke_sessions(db, target.id)
  target.is_active = req.is_active
  if req.is_active:
    target.awaiting_approval = False
  db.commit()
  return _admin_view(db, target)


@admin_router.put('/{username}/password', status_code=204)
def reset_password(
  username: str,
  req: PasswordReset,
  _admin: Annotated[UserModel, Depends(require_admin)],
  db: Annotated[Session, Depends(get_db)],
) -> Response:
  """Set a new password chosen by the admin; the user's logins end and their API keys are deleted.

  Args:
    username: Username of the user.
    req: The new password.
    _admin: The admin making the request.
    db: Database session.

  Returns:
    An empty response.
  """
  target = _get_user(db, username)
  target.password_hash = hash_password(req.new_password)
  revoke_sessions(db, target.id)
  db.execute(delete(ApiKeyModel).where(ApiKeyModel.user_id == target.id))
  db.commit()
  return Response(status_code=status.HTTP_204_NO_CONTENT)


@admin_router.delete('/{username}', status_code=204)
def delete_user(
  username: str,
  admin: Annotated[UserModel, Depends(require_admin)],
  db: Annotated[Session, Depends(get_db)],
) -> Response:
  """Deletes the user together with their whole collection.

  Args:
    username: Username of the user to delete.
    admin: The admin making the request.
    db: Database session.

  Returns:
    An empty response.
  """
  target = _get_user(db, username)
  if target.id == admin.id:
    raise HTTPException(status_code=400, detail='Delete your own account from your profile')
  delete_user_and_data(db, target)
  return Response(status_code=status.HTTP_204_NO_CONTENT)
