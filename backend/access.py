# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Collection ownership and sharing rules.

Every wine, cellar location, merchant and image belongs to exactly one user (its owner).
An owner can grant other users read-only or read/write access to their whole collection.

Users see their own collection merged with every collection shared with them, so a
household can work on one shared collection as if it were each member's own.
"""

from dataclasses import dataclass
from typing import Final, Literal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.models import CellarLocationModel, CollectionShareModel, SharePermission, UserModel

OWNER: Final = 'owner'

type Permission = Literal['owner', 'write', 'read']


@dataclass(frozen=True)
class Access:
  """A user's access to one collection.

  Attributes:
    owner: Username of the collection's owner.
    permission: "owner", "write" or "read".
  """

  owner: str  # username of the collection owner
  permission: Permission  # "owner", "write" or "read"

  @property
  def writable(self) -> bool:
    """Whether entries in this collection may be changed."""
    return self.permission != SharePermission.READ.value


def access_map(db: Session, user: UserModel) -> dict[int, Access]:
  """All collections visible to `user`, keyed by owner id (including the user's own).

  Args:
    db: Database session.
    user: The authenticated user.

  Returns:
    The access to each collection, by the owner's user id.
  """
  rows = db.execute(
    select(UserModel.id, UserModel.username, CollectionShareModel.permission)
    .join(CollectionShareModel, CollectionShareModel.owner_id == UserModel.id)
    .where(CollectionShareModel.grantee_id == user.id)
  ).all()
  result = {owner_id: Access(name, perm.value) for owner_id, name, perm in rows}
  result[user.id] = Access(user.username, OWNER)
  return result


def permission_on(db: Session, user: UserModel, owner_id: int) -> Permission | None:
  """Return "owner", "write", "read" or None if `user` cannot access `owner_id`'s collection.

  Args:
    db: Database session.
    user: The authenticated user.
    owner_id: User id of the collection's owner.

  Returns:
    The permission, or None without access.
  """
  if user.id == owner_id:
    return OWNER
  share = db.scalar(
    select(CollectionShareModel).where(
      CollectionShareModel.owner_id == owner_id,
      CollectionShareModel.grantee_id == user.id,
    )
  )
  return share.permission.value if share else None


def require_access(db: Session, user: UserModel, owner_id: int, *, write: bool, not_found: str) -> None:
  """Make sure `user` may see the collection (and change it, with `write`).

  Args:
    db: Database session.
    user: The authenticated user.
    owner_id: User id of the collection's owner.
    write: Whether the user needs write access.
    not_found: Error message when the collection is not visible to the user.

  Raises:
    HTTPException: 404 if not visible, 403 if read-only and `write` is set.
  """
  perm = permission_on(db, user, owner_id)
  if perm is None:
    # Do not reveal that the object exists in someone else's collection
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=not_found)
  if write and perm == SharePermission.READ.value:
    raise HTTPException(
      status_code=status.HTTP_403_FORBIDDEN,
      detail='Read-only access to this collection',
    )


def resolve_owner(db: Session, user: UserModel, owner: str | None, *, write: bool) -> UserModel:
  """Resolve an explicit `owner` query parameter (username) to the collection owner.

  Args:
    db: Database session.
    user: The authenticated user.
    owner: The username; None or empty for the own collection.
    write: Whether the user needs write access.

  Returns:
    The owner; `user` for the own collection.

  Raises:
    HTTPException: 404 if the collection does not exist or is not visible, 403 if it is read-only and `write` is set.
  """
  if owner in {None, '', user.username}:
    return user
  owner_user = db.scalar(select(UserModel).where(UserModel.username == owner))
  if owner_user is None:
    raise HTTPException(status_code=404, detail='Collection not found')
  require_access(db, user, owner_user.id, write=write, not_found='Collection not found')
  return owner_user


def default_owner(db: Session, user: UserModel) -> UserModel:
  """Owner of the collection that receives new entries: the user's chosen default if still writable, else their own.

  Args:
    db: Database session.
    user: The authenticated user.

  Returns:
    The owner.
  """
  if user.default_owner_id is None or user.default_owner_id == user.id:
    return user
  perm = permission_on(db, user, user.default_owner_id)
  if perm is None or perm == SharePermission.READ.value:
    return user
  return db.get(UserModel, user.default_owner_id) or user


def default_location(db: Session, user: UserModel) -> str | None:
  """Id of the user's default cellar rack, or None if none is chosen or it is no longer visible.

  Args:
    db: Database session.
    user: The authenticated user.

  Returns:
    The rack's id, or None.
  """
  if user.default_location_id is None:
    return None
  location = db.get(CellarLocationModel, user.default_location_id)
  if location is None or permission_on(db, user, location.owner_id) is None:
    return None
  return location.id
