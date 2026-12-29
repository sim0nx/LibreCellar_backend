# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""User management from the command line.

python -m backend.cli create-user alice [--admin]
python -m backend.cli set-password alice
python -m backend.cli list-users
"""

import argparse
import getpass
import re
import sys

from sqlalchemy import select

from backend.database import SessionLocal, run_migrations
from backend.models import UserModel
from backend.security import hash_password


def _ask_password() -> str:
  password = getpass.getpass('Password: ')
  if len(password) < 8:
    sys.exit('Password must be at least 8 characters')
  if password != getpass.getpass('Repeat password: '):
    sys.exit('Passwords do not match')
  return password


def main(argv: list[str] | None = None) -> None:
  """Run the command given in `argv` (default: the process arguments).

  Args:
    argv: Command-line arguments without the program name.
  """
  parser = argparse.ArgumentParser(prog='python -m backend.cli')
  sub = parser.add_subparsers(dest='command', required=True)
  create = sub.add_parser('create-user', help='Create a user')
  create.add_argument('username')
  create.add_argument('--admin', action='store_true', help='Grant admin rights')
  passwd = sub.add_parser('set-password', help="Set a user's password")
  passwd.add_argument('username')
  sub.add_parser('list-users', help='List all users')
  args = parser.parse_args(argv)

  run_migrations()
  with SessionLocal() as db:
    if args.command == 'list-users':
      for u in db.scalars(select(UserModel).order_by(UserModel.username)):
        state = '' if u.is_active else ' (waiting for approval)' if u.awaiting_approval else ' (disabled)'
        print(f'{u.username}{" (admin)" if u.is_admin else ""}{state}')
      return

    user = db.scalar(select(UserModel).where(UserModel.username == args.username))
    if args.command == 'create-user':
      if not re.fullmatch(r'[A-Za-z0-9_.@-]{1,64}', args.username):
        sys.exit('Username may only contain letters, digits and _ . @ -')
      if user is not None:
        sys.exit(f'User {args.username!r} already exists')
      db.add(
        UserModel(
          username=args.username,
          password_hash=hash_password(_ask_password()),
          is_admin=args.admin,
        )
      )
    else:
      if user is None:
        sys.exit(f'User {args.username!r} not found')
      user.password_hash = hash_password(_ask_password())
    db.commit()
    print('Done')


if __name__ == '__main__':
  main()
