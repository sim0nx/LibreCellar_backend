# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The user's own list of grape varieties, suggested when entering wines."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.access import access_map
from backend.auth import authenticate_data
from backend.database import get_db
from backend.models import Grape, GrapeModel, UserModel, WineModel

router = APIRouter(prefix='/api/me/grapes', tags=['grapes'])

DEFAULT_RED = [
    'Aglianico', 'Barbera', 'Blaufränkisch', 'Cabernet Franc', 'Cabernet Sauvignon',
    'Carignan', 'Carménère', 'Cinsault', 'Corvina', 'Dornfelder', 'Gamay', 'Grenache',
    'Malbec', 'Merlot', 'Montepulciano', 'Mourvèdre', 'Nebbiolo', "Nero d'Avola",
    'Petit Verdot', 'Pinot Noir', 'Pinotage', 'Primitivo', 'Sangiovese', 'Syrah',
    'Tannat', 'Tempranillo', 'Touriga Nacional', 'Zinfandel', 'Zweigelt',
]  # fmt: skip
DEFAULT_WHITE = [
    'Albariño', 'Assyrtiko', 'Auxerrois', 'Chardonnay', 'Chenin Blanc', 'Elbling',
    'Fiano', 'Furmint', 'Garganega', 'Gewürztraminer', 'Glera', 'Godello',
    'Grüner Veltliner', 'Marsanne', 'Muscat', 'Pinot Blanc', 'Pinot Gris', 'Riesling',
    'Rivaner', 'Roussanne', 'Sauvignon Blanc', 'Sémillon', 'Silvaner', 'Torrontés',
    'Trebbiano', 'Verdejo', 'Vermentino', 'Viognier',
]  # fmt: skip
DEFAULTS = [Grape(name=n, color='RED') for n in DEFAULT_RED] + [Grape(name=n, color='WHITE') for n in DEFAULT_WHITE]


def _rows(db: Session, user: UserModel) -> list[GrapeModel]:
  return list(db.scalars(select(GrapeModel).where(GrapeModel.owner_id == user.id).order_by(GrapeModel.name)))


def _in_use(db: Session, user: UserModel) -> set[str]:
  """Grapes (casefolded) named on any wine the user can see, also wines without bottles left.

  Args:
    db: Database session.
    user: The authenticated user.

  Returns:
    The casefolded grape names.
  """
  owner_ids = list(access_map(db, user))
  varietals = db.scalars(select(WineModel.varietal).where(WineModel.owner_id.in_(owner_ids), WineModel.varietal.is_not(None)))
  grapes = set()
  for varietal in varietals:
    if varietal is None:
      continue
    for grape in varietal.split(','):
      if grape.strip():
        grapes.add(grape.strip().casefold())
  return grapes


def _replace(db: Session, user: UserModel, grapes: list[Grape]) -> None:
  db.execute(delete(GrapeModel).where(GrapeModel.owner_id == user.id))
  db.add_all(GrapeModel(owner_id=user.id, name=g.name, color=g.color) for g in grapes)


@router.get('', response_model=list[Grape])
def get_grapes(user: Annotated[UserModel, Depends(authenticate_data)], db: Annotated[Session, Depends(get_db)]) -> list[GrapeModel] | list[Grape]:
  """The user's grapes; the built-in defaults while the user has none of their own.

  Args:
    user: The authenticated user.
    db: Database session.

  Returns:
    The grapes; own ones by name.
  """
  return _rows(db, user) or DEFAULTS


@router.put('', response_model=list[Grape])
def put_grapes(
  grapes: list[Grape],
  user: Annotated[UserModel, Depends(authenticate_data)],
  db: Annotated[Session, Depends(get_db)],
) -> list[GrapeModel] | list[Grape]:
  """Replace the whole list. An empty list falls back to the defaults.

  Grapes still named on a wine cannot be removed (changing their colour is fine).

  Args:
    grapes: The new list.
    user: The authenticated user.
    db: Database session.

  Returns:
    The saved list, or the defaults if it is empty.
  """
  seen: set[str] = set()
  for g in grapes:
    g.name = g.name.strip()
    if not g.name:
      raise HTTPException(status_code=422, detail='Grape names must not be blank')
    if g.name.casefold() in seen:
      raise HTTPException(status_code=422, detail=f"'{g.name}' is listed twice")
    seen.add(g.name.casefold())
  kept = {g.name.casefold() for g in grapes or DEFAULTS}
  in_use = _in_use(db, user)
  blocked = sorted(g.name for g in _rows(db, user) or DEFAULTS if g.name.casefold() not in kept and g.name.casefold() in in_use)
  if blocked:
    raise HTTPException(
      status_code=409,
      detail=f'Still used by wines, cannot be removed: {", ".join(blocked)}',
    )
  _replace(db, user, grapes)
  db.commit()
  return _rows(db, user) or DEFAULTS


@router.delete('', status_code=204)
def reset_grapes(user: Annotated[UserModel, Depends(authenticate_data)], db: Annotated[Session, Depends(get_db)]) -> Response:
  """Go back to the built-in defaults; own grapes still named on a wine are kept.

  Args:
    user: The authenticated user.
    db: Database session.

  Returns:
    An empty response.
  """
  defaults = {g.name.casefold() for g in DEFAULTS}
  in_use = _in_use(db, user)
  keep = [Grape.model_validate(r) for r in _rows(db, user) if r.name.casefold() in in_use and r.name.casefold() not in defaults]
  # Without kept grapes no rows at all, so later changes to the defaults apply
  _replace(db, user, DEFAULTS + keep if keep else [])
  db.commit()
  return Response(status_code=status.HTTP_204_NO_CONTENT)
