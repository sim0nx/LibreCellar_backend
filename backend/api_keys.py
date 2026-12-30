# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The user's own API keys, for scripts and other programs.

A key looks like `lck_<id>_<secret>` and is sent as `Authorization: Bearer <key>`. What keys may do
is decided by the dependencies in backend.auth: only the cellar data, never the account itself.
"""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.auth import authenticate
from backend.database import get_db
from backend.models import ApiKeyCreate, ApiKeyCreated, ApiKeyInfo, ApiKeyModel, UserModel
from backend.security import new_api_key

router = APIRouter(prefix='/api/me/api-keys', tags=['api keys'])

MAX_KEYS = 50


@router.get('')
def list_api_keys(user: Annotated[UserModel, Depends(authenticate)], db: Annotated[Session, Depends(get_db)]) -> list[ApiKeyInfo]:
  """The own API keys, newest first.

  Args:
    user: The authenticated user.
    db: Database session.

  Returns:
    The keys' details, without the keys themselves.
  """
  keys = db.scalars(select(ApiKeyModel).where(ApiKeyModel.user_id == user.id).order_by(ApiKeyModel.created_at.desc(), ApiKeyModel.id.desc()))
  return [ApiKeyInfo.model_validate(k) for k in keys]


@router.post('', status_code=201)
def create_api_key(req: ApiKeyCreate, user: Annotated[UserModel, Depends(authenticate)], db: Annotated[Session, Depends(get_db)]) -> ApiKeyCreated:
  """Create an API key. The answer is the only time the key itself is shown.

  Args:
    req: Name, permission and expiry of the key.
    user: The authenticated user.
    db: Database session.

  Returns:
    The key's details and, only this once, the key itself.
  """
  if req.expires_at is not None and req.expires_at <= datetime.now(UTC):
    raise HTTPException(status_code=422, detail='The expiry date must be in the future')
  if (db.scalar(select(func.count()).select_from(ApiKeyModel).where(ApiKeyModel.user_id == user.id)) or 0) >= MAX_KEYS:
    raise HTTPException(status_code=409, detail=f'No more than {MAX_KEYS} API keys, please delete unused ones')
  new = new_api_key()
  key = ApiKeyModel(
    user_id=user.id,
    name=req.name.strip() or 'API key',
    key_id=new.key_id,
    secret_hash=new.secret_hash,
    can_write=req.can_write,
    expires_at=req.expires_at.astimezone(UTC) if req.expires_at else None,
  )
  db.add(key)
  db.commit()
  return ApiKeyCreated(**ApiKeyInfo.model_validate(key).model_dump(), key=new.token)


@router.delete('/{key_id}', status_code=204)
def delete_api_key(key_id: str, user: Annotated[UserModel, Depends(authenticate)], db: Annotated[Session, Depends(get_db)]) -> Response:
  """Delete an own API key; it stops working at once.

  Args:
    key_id: Public part of the key, see `ApiKeyInfo`.
    user: The authenticated user.
    db: Database session.

  Returns:
    An empty response.
  """
  key = db.scalar(select(ApiKeyModel).where(ApiKeyModel.key_id == key_id, ApiKeyModel.user_id == user.id))
  if key is None:
    raise HTTPException(status_code=404, detail='API key not found')
  db.delete(key)
  db.commit()
  return Response(status_code=status.HTTP_204_NO_CONTENT)
