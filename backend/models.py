# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Database tables (SQLAlchemy) and API schemas (Pydantic)."""

import enum
from datetime import UTC, datetime
from typing import Annotated, Literal, overload

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import (
  Boolean,
  DateTime,
  Enum,
  Float,
  ForeignKey,
  Integer,
  MetaData,
  String,
  Text,
  UniqueConstraint,
  false,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Explicit constraint names so Alembic migrations (incl. SQLite batch mode) are deterministic
NAMING_CONVENTION = {
  'ix': 'ix_%(column_0_label)s',
  'uq': 'uq_%(table_name)s_%(column_0_name)s',
  'ck': 'ck_%(table_name)s_%(constraint_name)s',
  'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s',
  'pk': 'pk_%(table_name)s',
}


class Base(DeclarativeBase):
  """Declarative base of all tables, with deterministic constraint names.

  Attributes:
    metadata: Definitions of all tables; also names their constraints.
  """

  metadata = MetaData(naming_convention=NAMING_CONVENTION)


def utcnow() -> datetime:
  """The current time in UTC (column default).

  Returns:
    The time.
  """
  return datetime.now(UTC)


class SharePermission(enum.StrEnum):
  """Access level a collection owner grants to another user.

  Attributes:
    READ: May look only.
    WRITE: May also add, change and delete everything in the collection.
  """

  READ = 'read'
  WRITE = 'write'


# ==============================================================================
# 2. SQLAlchemy 2.1+ Models
# ==============================================================================
class UserModel(Base):
  """A user account; owns one collection (wines, cellar locations, merchants, pictures).

  Attributes:
    id: Primary key.
    username: Name to log in with.
    password_hash: argon2 hash; None if the user has no password.
    is_admin: May manage users.
    is_active: May log in.
    awaiting_approval: New account from an OIDC login that no admin has enabled yet.
    default_owner_id: Id of the user whose collection new entries go to; None for the own one.
    default_location_id: Id of the rack the apps show first, if one is chosen.
    first_name: First name.
    last_name: Last name.
    email: E-mail address.
    created_at: When it was created (UTC).
    last_activity_at: Last authenticated request (UTC, to the minute); None if there was none.
  """

  __tablename__ = 'users'

  id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
  username: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
  # NULL: no password, the user logs in through the OIDC provider only
  password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
  is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
  is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
  # New account from an OIDC login that no admin has enabled yet (is_active is false then)
  awaiting_approval: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
  # Collection that receives new entries (e.g. a household collection shared read/write);
  # NULL means the user's own collection
  default_owner_id: Mapped[int | None] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'), nullable=True)
  # Cellar rack the apps show first (own or shared); NULL: none chosen. No foreign key: a rack
  # that is gone or no longer visible to the user simply counts as none
  default_location_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
  first_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
  last_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
  email: Mapped[str | None] = mapped_column(String(255), nullable=True)
  # Set automatically (UTC)
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
  last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class UserSessionModel(Base):
  """A login of the web or Android app; the client holds a random token, only its SHA-256 is stored.

  Attributes:
    id: Primary key.
    user_id: The user it belongs to.
    token_hash: SHA-256 of the token.
    created_at: When the user logged in (UTC).
    expires_at: End of validity (UTC); moves on while the login is in use.
  """

  __tablename__ = 'user_sessions'

  id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
  user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False)
  token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
  expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ApiKeyModel(Base):
  """A key for scripts and other programs to use the API as the user; only the SHA-256 of its secret part is stored.

  Attributes:
    id: Primary key.
    user_id: The user it belongs to.
    name: Name the user gave it.
    key_id: Public part of the key.
    secret_hash: SHA-256 of the secret part.
    can_write: May change data, not only read it.
    created_at: When it was created (UTC).
    expires_at: End of validity (UTC); None if it never expires.
    last_used_at: Last request with it (UTC, to the minute); None if there was none.
  """

  __tablename__ = 'api_keys'

  id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
  user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False)
  name: Mapped[str] = mapped_column(String(100), nullable=False)
  # Public part of the key (`lck_<key_id>_<secret>`), shown so the user can tell keys apart
  key_id: Mapped[str] = mapped_column(String(16), unique=True, index=True, nullable=False)
  secret_hash: Mapped[str] = mapped_column(String(64), nullable=False)
  can_write: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
  expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
  last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OidcIdentityModel(Base):
  """Connects a login at the OIDC provider (issuer and subject never change) with a user.

  Attributes:
    id: Primary key.
    user_id: The user it belongs to.
    issuer: The provider's issuer address.
    subject: The user's id at the provider.
    created_at: When it was created (UTC).
  """

  __tablename__ = 'oidc_identities'
  __table_args__ = (UniqueConstraint('issuer', 'subject'),)

  id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
  user_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False)
  issuer: Mapped[str] = mapped_column(String(255), nullable=False)
  subject: Mapped[str] = mapped_column(String(255), nullable=False)
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class OidcTicketModel(Base):
  """A login the provider confirmed, until the web app picks it up; the browser holds the ticket.

  Attributes:
    token_hash: SHA-256 of the ticket.
    issuer: The provider's issuer address.
    subject: The user's id at the provider.
    email: E-mail address, only if the provider has verified it.
    username: Username at the provider, if it sends one.
    first_name: First name.
    last_name: Last name.
    attempts: Passwords tried so far to connect a local account.
    expires_at: End of validity (UTC).
  """

  __tablename__ = 'oidc_tickets'

  token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
  issuer: Mapped[str] = mapped_column(String(255), nullable=False)
  subject: Mapped[str] = mapped_column(String(255), nullable=False)
  # Only an address verified by the provider
  email: Mapped[str | None] = mapped_column(String(255), nullable=True)
  username: Mapped[str | None] = mapped_column(String(64), nullable=True)
  first_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
  last_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
  # Passwords entered while connecting a local account; more than a few are refused
  attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
  expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CollectionShareModel(Base):
  """Grants `grantee` access to the whole collection (wines, cellar grid, merchants) of `owner`.

  Attributes:
    id: Primary key.
    owner_id: The user who shares their collection.
    grantee_id: The user who gets access.
    permission: What the grantee may do.
    created_at: When it was created (UTC); changing the permission keeps it.
  """

  __tablename__ = 'collection_shares'
  __table_args__ = (UniqueConstraint('owner_id', 'grantee_id'),)

  id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
  owner_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False)
  grantee_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False)
  permission: Mapped[SharePermission] = mapped_column(
    Enum(
      SharePermission,
      name='share_permission',
      native_enum=False,
      values_callable=lambda e: [m.value for m in e],
    ),
    nullable=False,
  )
  created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ImageModel(Base):
  """An uploaded bottle picture, stored under IMAGE_DIR/<owner id>/<filename>.

  Attributes:
    filename: File name, generated when uploading.
    owner_id: The user whose collection it belongs to.
    uploaded_at: When it was uploaded (UTC).
  """

  __tablename__ = 'images'

  filename: Mapped[str] = mapped_column(String(128), primary_key=True)
  owner_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False)
  uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class WineModel(Base):
  """A wine in a collection; `quantity` bottles, optionally placed in a cellar slot.

  Attributes:
    id: Primary key.
    owner_id: The user whose collection it belongs to.
    name: Its name.
    vintage: Year.
    country: Country.
    region: Wine region.
    varietal: Grape varieties, separated by commas.
    producer: The winery.
    wine_type: RED, WHITE, ROSE, SPARKLING, DESSERT or FORTIFIED.
    purchase_date: Day of purchase (yyyy-MM-dd).
    alcohol_percent: Alcohol by volume, in percent.
    size: Bottle size, e.g. "0.75L".
    tasting_rating: Stars, 1 to 5; None if not rated.
    comments: Tasting notes.
    purchase_price: Price of one bottle.
    currency: Currency of the price (ISO 4217).
    purchase_location: Name of the merchant, as text (no link to the merchant entry).
    photo_url: File name of the uploaded front picture, or `preset_...` for a picture built into the Android app.
    photo_back_url: File name of the uploaded back label picture.
    barcode: Barcode on the bottle.
    price_tier: CHEAP, NORMAL, MEDIUM, EXPENSIVE or VERY_EXPENSIVE.
    quantity: Bottles in stock.
    location_id: Id of the rack, if placed in one.
    slot_row: Row in the rack, from 0; None without a slot.
    slot_column: Slot in the row, from 0; None without a slot.
    slot_label: The slot as shown to users, e.g. "Row 1, Slot 2".
  """

  __tablename__ = 'wines'

  id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
  owner_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False)
  name: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
  vintage: Mapped[int] = mapped_column(Integer, nullable=False)
  country: Mapped[str | None] = mapped_column(String(100), nullable=True)
  region: Mapped[str | None] = mapped_column(String(100), nullable=True)
  varietal: Mapped[str | None] = mapped_column(String(100), nullable=True)
  producer: Mapped[str | None] = mapped_column(String(255), nullable=True)
  wine_type: Mapped[str] = mapped_column(String(32), default='RED')
  purchase_date: Mapped[str | None] = mapped_column(String(32), nullable=True)
  alcohol_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
  size: Mapped[str] = mapped_column(String(32), default='0.75L')
  tasting_rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
  comments: Mapped[str | None] = mapped_column(Text, nullable=True)
  purchase_price: Mapped[float | None] = mapped_column(Float, nullable=True)
  # ISO 4217 code of purchase_price, e.g. "EUR"
  currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
  purchase_location: Mapped[str | None] = mapped_column(String(255), nullable=True)
  photo_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
  # Optional second picture: the back label
  photo_back_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
  barcode: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
  price_tier: Mapped[str] = mapped_column(String(32), default='NORMAL')
  quantity: Mapped[int] = mapped_column(Integer, default=1)
  location_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
  slot_row: Mapped[int | None] = mapped_column(Integer, nullable=True)
  slot_column: Mapped[int | None] = mapped_column(Integer, nullable=True)
  slot_label: Mapped[str | None] = mapped_column(String(64), nullable=True)


class CellarLocationModel(Base):
  """A cellar rack: a grid of `rows` x `columns` slots.

  Attributes:
    id: Primary key.
    owner_id: The user whose collection it belongs to.
    name: Its name.
    rows: Number of rows.
    columns: Slots per row.
    description: Free text.
    temperature_celsius: Temperature, in degrees Celsius.
    humidity_percent: Relative humidity, in percent.
    color_hex: Colour in the apps, e.g. "#58111A".
  """

  __tablename__ = 'cellar_locations'

  id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
  owner_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False)
  name: Mapped[str] = mapped_column(String(255), nullable=False)
  rows: Mapped[int] = mapped_column(Integer, nullable=False)
  columns: Mapped[int] = mapped_column(Integer, nullable=False)
  description: Mapped[str | None] = mapped_column(Text, nullable=True)
  temperature_celsius: Mapped[float | None] = mapped_column(Float, nullable=True)
  humidity_percent: Mapped[float | None] = mapped_column(Float, nullable=True)
  color_hex: Mapped[str] = mapped_column(String(16), default='#58111A')


class SupplierModel(Base):
  """A merchant where wines are bought.

  Attributes:
    id: Primary key.
    owner_id: The user whose collection it belongs to.
    name: Its name.
    contact_name: Contact person.
    email: E-mail address.
    phone: Phone number.
    website: Web address.
    city: City.
    country: Country.
    notes: Free text.
    type: Kind of merchant, "Wine Merchant" by default.
    date_added: Day it was added (yyyy-MM-dd).
  """

  __tablename__ = 'suppliers'

  id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
  owner_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False)
  name: Mapped[str] = mapped_column(String(255), nullable=False)
  contact_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
  email: Mapped[str | None] = mapped_column(String(255), nullable=True)
  phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
  website: Mapped[str | None] = mapped_column(String(255), nullable=True)
  city: Mapped[str | None] = mapped_column(String(100), nullable=True)
  country: Mapped[str | None] = mapped_column(String(100), nullable=True)
  notes: Mapped[str | None] = mapped_column(Text, nullable=True)
  type: Mapped[str] = mapped_column(
    String(64),
    nullable=False,
    default='Wine Merchant',
    server_default='Wine Merchant',
  )
  date_added: Mapped[str | None] = mapped_column(String(32), nullable=True)


class GrapeModel(Base):
  """A grape variety of a user's own list (suggested when entering wines).

  Attributes:
    id: Primary key.
    owner_id: The user whose list it is on.
    name: Name of the grape variety.
    color: RED or WHITE.
  """

  __tablename__ = 'grapes'
  __table_args__ = (UniqueConstraint('owner_id', 'name'),)

  id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
  owner_id: Mapped[int] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True, nullable=False)
  name: Mapped[str] = mapped_column(String(100), nullable=False)
  color: Mapped[str] = mapped_column(String(8), nullable=False)  # "RED" or "WHITE"


# ==============================================================================
# 3. Pydantic 2.14+ Schemas
# ==============================================================================
class Wine(BaseModel):
  """A wine as sent and received by the API.

  Attributes:
    model_config: Lets the schema be read from database rows.
    id: Id, chosen by the client when creating it.
    name: Its name.
    vintage: Year.
    country: Country.
    region: Wine region.
    varietal: Grape varieties, separated by commas.
    producer: The winery.
    wine_type: RED, WHITE, ROSE, SPARKLING, DESSERT or FORTIFIED.
    purchase_date: Day of purchase (yyyy-MM-dd).
    alcohol_percent: Alcohol by volume, in percent.
    size: Bottle size, e.g. "0.75L".
    tasting_rating: Stars, 1 to 5; None if not rated.
    comments: Tasting notes.
    purchase_price: Price of one bottle.
    currency: Currency of the price (ISO 4217).
    purchase_location: Name of the merchant, as text (no link to the merchant entry).
    photo_url: File name of the uploaded front picture, or `preset_...` for a picture built into the Android app.
    photo_back_url: File name of the uploaded back label picture.
    barcode: Barcode on the bottle.
    price_tier: CHEAP, NORMAL, MEDIUM, EXPENSIVE or VERY_EXPENSIVE.
    quantity: Bottles in stock.
    location_id: Id of the rack, if placed in one.
    slot_row: Row in the rack, from 0; None without a slot.
    slot_column: Slot in the row, from 0; None without a slot.
    slot_label: The slot as shown to users, e.g. "Row 1, Slot 2".
  """

  model_config = ConfigDict(from_attributes=True)

  id: str
  name: str
  vintage: int
  country: str | None = None
  region: str | None = None
  varietal: str | None = None
  producer: str | None = None
  wine_type: str = 'RED'
  purchase_date: str | None = None
  alcohol_percent: float | None = None
  size: str = '0.75L'
  tasting_rating: int | None = None
  comments: str | None = None
  purchase_price: float | None = None
  # ISO 4217 code of purchase_price, e.g. "EUR"; None for entries saved before currencies existed
  currency: str | None = Field(None, pattern=r'^[A-Z]{3}$')
  purchase_location: str | None = None
  photo_url: str | None = None
  photo_back_url: str | None = None
  barcode: str | None = None
  price_tier: str = 'NORMAL'
  quantity: int = 1
  location_id: str | None = None
  slot_row: int | None = None
  slot_column: int | None = None
  slot_label: str | None = None


class CellarLocation(BaseModel):
  """A cellar rack as sent and received by the API.

  Attributes:
    model_config: Lets the schema be read from database rows.
    id: Id, chosen by the client when creating it.
    name: Its name.
    rows: Number of rows.
    columns: Slots per row.
    description: Free text.
    temperature_celsius: Temperature, in degrees Celsius.
    humidity_percent: Relative humidity, in percent.
    color_hex: Colour in the apps, e.g. "#58111A".
  """

  model_config = ConfigDict(from_attributes=True)

  id: str
  name: str
  rows: int
  columns: int
  description: str | None = None
  temperature_celsius: float | None = None
  humidity_percent: float | None = None
  color_hex: str = '#58111A'


class Supplier(BaseModel):
  """A merchant as sent and received by the API.

  Attributes:
    model_config: Lets the schema be read from database rows.
    id: Id, chosen by the client when creating it.
    name: Its name.
    contact_name: Contact person.
    email: E-mail address.
    phone: Phone number.
    website: Web address.
    city: City.
    country: Country.
    notes: Free text.
    type: Kind of merchant, "Wine Merchant" by default.
    date_added: Day it was added (yyyy-MM-dd).
  """

  model_config = ConfigDict(from_attributes=True)

  id: str
  name: str
  contact_name: str | None = None
  email: str | None = None
  phone: str | None = None
  website: str | None = None
  city: str | None = None
  country: str | None = None
  notes: str | None = None
  type: str = Field('Wine Merchant', max_length=64)
  # ISO date (yyyy-MM-dd); set to today when a merchant is created without one
  date_added: str | None = None


class AssignSlotRequest(BaseModel):
  """Place a wine in a rack slot, or take it out of its rack.

  Attributes:
    wine_id: Id of the wine.
    location_id: Id of the rack; None takes the wine out of its rack.
    slot_row: Row in the rack, from 0; None for no particular slot.
    slot_column: Slot in the row, from 0; None for no particular slot.
  """

  wine_id: str
  location_id: str | None = None  # None removes the wine from its rack
  slot_row: int | None = None
  slot_column: int | None = None


class InventoryChangeResponse(BaseModel):
  """Result of adding a bottle of a wine.

  Attributes:
    wine_id: Id of the wine.
    previous_quantity: Bottles before.
    remaining_quantity: Bottles now in stock.
    message: What happened, as text.
  """

  wine_id: str
  previous_quantity: int
  remaining_quantity: int
  message: str


class DecrementInventoryResponse(BaseModel):
  """Result of taking a bottle of a wine.

  Attributes:
    wine_id: Id of the wine.
    previous_quantity: Bottles before.
    remaining_quantity: Bottles now in stock.
    message: What happened, as text.
  """

  wine_id: str
  previous_quantity: int
  remaining_quantity: int
  message: str


class ImageUploadResponse(BaseModel):
  """A stored bottle picture: its file name and the URL to fetch it.

  Attributes:
    filename: File name, for the wine's `photo_url` or `photo_back_url`.
    url: Path to fetch it from, e.g. "/api/images/<filename>".
  """

  filename: str
  url: str


class SharedAccessInfo(BaseModel):
  """Added to every returned wine, location and merchant.

  Attributes:
    owner: Username of the collection's owner.
    access: "owner", "write" or "read".
  """

  owner: str  # username of the collection owner
  access: str  # "owner", "write" or "read"


class WineOut(Wine, SharedAccessInfo):
  """A wine together with the collection it belongs to."""


class CellarLocationOut(CellarLocation, SharedAccessInfo):
  """A cellar rack together with the collection it belongs to."""


class SupplierOut(Supplier, SharedAccessInfo):
  """A merchant together with the collection it belongs to."""


@overload
def as_utc(value: datetime) -> datetime: ...
@overload
def as_utc(value: None) -> None: ...
def as_utc(value: datetime | None) -> datetime | None:
  """Mark a naive datetime as UTC.

  SQLite drops time zones; all stored datetimes are UTC.

  Args:
    value: A datetime read from the database, or None.

  Returns:
    `value` with UTC as time zone if it had none, else unchanged.
  """
  if value is not None and value.tzinfo is None:
    return value.replace(tzinfo=UTC)
  return value


UtcDatetime = Annotated[datetime, AfterValidator(as_utc)]

NameField = Annotated[str | None, Field(default=None, max_length=100)]


class UserInfo(BaseModel):
  """The authenticated user's profile.

  Attributes:
    username: Name to log in with.
    is_admin: May manage users.
    default_collection: Username of the owner of the collection new entries go to.
    default_location: Id of the rack the apps show first; None if none is chosen or it is no longer visible.
    first_name: First name.
    last_name: Last name.
    email: E-mail address.
    has_password: Can log in with a password; False if only through the OIDC provider.
    oidc_connected: Connected with a login at the OIDC provider.
    created_at: When it was created (UTC).
    last_activity_at: Last authenticated request (UTC, to the minute); None if there was none.
  """

  username: str
  is_admin: bool
  # Owner username of the collection new entries go to
  default_collection: str | None = None
  # Id of the cellar rack the apps show first; None when none is chosen (or it is no longer visible)
  default_location: str | None = None
  first_name: str | None = None
  last_name: str | None = None
  email: str | None = None
  # False: the user logs in through the OIDC provider only
  has_password: bool = True
  # The account is connected with a login at the OIDC provider
  oidc_connected: bool = False
  created_at: UtcDatetime | None = None
  last_activity_at: UtcDatetime | None = None


class ProfileUpdate(BaseModel):
  """Changes to the own profile.

  Attributes:
    first_name: First name.
    last_name: Last name.
    email: E-mail address.
  """

  first_name: NameField
  last_name: NameField
  email: EmailStr | None = None


class AccountDeletion(BaseModel):
  """Request to delete the own account.

  Attributes:
    password: The password, to confirm; None if the account has none.
  """

  # Confirms deleting the account and everything in it; none for accounts without a password
  password: str | None = None


class LoginRequest(BaseModel):
  """Login credentials of the web or Android app.

  Attributes:
    username: The username.
    password: The password.
  """

  username: str
  password: str


class LoginResponse(BaseModel):
  """A new session of the web or Android app: bearer token, its expiry and the user profile.

  Attributes:
    token: The bearer token.
    expires_at: End of validity (UTC); moves on while the login is in use.
    user: The user's profile.
  """

  token: str
  expires_at: UtcDatetime
  user: UserInfo


class OidcProviderInfo(BaseModel):
  """The OIDC provider as offered on the login page.

  Attributes:
    name: Name for the login button.
  """

  name: str


class LoginMethods(BaseModel):
  """Ways to log in besides username and password.

  Attributes:
    oidc: The OIDC provider; None if not set up.
  """

  oidc: OidcProviderInfo | None = None


class OidcResult(BaseModel):
  """Outcome of a login through the OIDC provider.

  "ok": logged in, see `login`. "link": local accounts have the same e-mail address, the password
  of one connects it. "pending": the account waits for an admin. "disabled": an admin blocked it.

  Attributes:
    status: What happened, see above.
    login: The new session, for "ok".
    email: The address in question, for "link".
  """

  status: Literal['ok', 'link', 'pending', 'disabled']
  login: LoginResponse | None = None
  email: str | None = None


class OidcLinkRequest(BaseModel):
  """Password of the local account to connect with the OIDC login.

  Attributes:
    password: The password.
  """

  password: str


class ApiKeyCreate(BaseModel):
  """Request for a new API key.

  Attributes:
    name: Name to recognise it by.
    can_write: May change data, not only read it.
    expires_at: End of validity, with a time zone; None if it never expires.
  """

  name: str = Field(min_length=1, max_length=100)
  can_write: bool = False
  expires_at: AwareDatetime | None = None


class ApiKeyInfo(BaseModel):
  """An API key as shown to its owner; the key itself cannot be shown again.

  Attributes:
    model_config: Lets the schema be read from database rows.
    key_id: Public part of the key.
    name: Name the user gave it.
    can_write: May change data, not only read it.
    created_at: When it was created (UTC).
    expires_at: End of validity (UTC); None if it never expires.
    last_used_at: Last request with it (UTC, to the minute); None if there was none.
  """

  model_config = ConfigDict(from_attributes=True)

  key_id: str
  name: str
  can_write: bool
  created_at: UtcDatetime
  expires_at: UtcDatetime | None = None
  last_used_at: UtcDatetime | None = None


class ApiKeyCreated(ApiKeyInfo):
  """A new API key, the only time the key itself is returned.

  Attributes:
    key: The key itself.
  """

  key: str


class UserStats(BaseModel):
  """Size of a user's collection, shown in user administration.

  Attributes:
    wines: Number of wine entries, also those without bottles left.
    bottles: Number of bottles in stock.
    racks: Number of racks.
    merchants: Number of merchants.
  """

  wines: int
  bottles: int
  racks: int
  merchants: int


class AdminUserView(BaseModel):
  """A user as shown in user administration.

  Attributes:
    username: Name to log in with.
    first_name: First name.
    last_name: Last name.
    email: E-mail address.
    is_admin: May manage users.
    is_active: May log in.
    awaiting_approval: New account from an OIDC login that no admin has enabled yet.
    has_password: Can log in with a password; False if only through the OIDC provider.
    oidc_connected: Connected with a login at the OIDC provider.
    created_at: When it was created (UTC).
    last_activity_at: Last authenticated request (UTC, to the minute); None if there was none.
    stats: Size of the collection.
  """

  username: str
  first_name: str | None = None
  last_name: str | None = None
  email: str | None = None
  is_admin: bool
  is_active: bool
  # New account from an OIDC login; enabling it lets the user in
  awaiting_approval: bool = False
  has_password: bool = True
  oidc_connected: bool = False
  created_at: UtcDatetime
  last_activity_at: UtcDatetime | None = None
  stats: UserStats


class AdminUserUpdate(BaseModel):
  """Changes an admin makes to a user.

  Attributes:
    first_name: First name.
    last_name: Last name.
    email: E-mail address.
    is_admin: May manage users.
    is_active: May log in.
  """

  first_name: NameField
  last_name: NameField
  email: EmailStr | None = None
  is_admin: bool
  is_active: bool


class PasswordReset(BaseModel):
  """A new password set by an admin.

  Attributes:
    new_password: The new password.
  """

  new_password: str = Field(min_length=8)


class DefaultCollectionUpdate(BaseModel):
  """Choice of the collection that receives new entries.

  Attributes:
    owner: Username of the owner; None (or the own name) for the own collection.
  """

  owner: str | None = None  # None or own username: the user's own collection


class DefaultLocationUpdate(BaseModel):
  """Choice of the cellar rack the apps show first.

  Attributes:
    location_id: Id of the rack; None for no default.
  """

  location_id: str | None = None  # None: no default rack


class UserCreate(BaseModel):
  """A new user created by an admin.

  Attributes:
    username: Name to log in with.
    password: The password.
    is_admin: May manage users.
    first_name: First name.
    last_name: Last name.
    email: E-mail address.
  """

  username: str = Field(min_length=1, max_length=64, pattern=r'^[A-Za-z0-9_.@-]+$')
  password: str = Field(min_length=8)
  is_admin: bool = False
  first_name: NameField
  last_name: NameField
  email: EmailStr | None = None


class PasswordChange(BaseModel):
  """Change of the own password.

  Attributes:
    current_password: The current password; None if the account has none yet.
    new_password: The new password.
  """

  # None for accounts without a password, which set their first one
  current_password: str | None = None
  new_password: str = Field(min_length=8)


class ShareUpdate(BaseModel):
  """Access level to grant, for a new or an existing share.

  Attributes:
    permission: What the user may do.
  """

  permission: SharePermission


class Share(BaseModel):
  """An outgoing grant: `username` may access the current user's collection.

  Attributes:
    username: Who has access.
    permission: What they may do.
    created_at: When it was created (UTC).
  """

  username: str
  permission: SharePermission
  created_at: UtcDatetime


class Collection(BaseModel):
  """A collection the current user can access; pass `owner` as query param to select it.

  Attributes:
    owner: Username of the collection's owner.
    permission: "owner", "write" or "read".
  """

  owner: str
  permission: str  # "owner", "write" or "read"


class Grape(BaseModel):
  """A grape variety in the user's list.

  Attributes:
    model_config: Lets the schema be read from database rows.
    name: Its name.
    color: RED or WHITE.
  """

  model_config = ConfigDict(from_attributes=True)

  name: str = Field(min_length=1, max_length=100)
  color: Literal['RED', 'WHITE']
