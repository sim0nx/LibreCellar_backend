# SPDX-FileCopyrightText: 2026 Georges Toth
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Check that the server version is the same in pyproject.toml, backend/__init__.py and uv.lock.

Run by prek before every commit; exits with status 1 and an explanation when they differ.
"""

import ast
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def project() -> tuple[str, str]:
  """Name and `version` of the project in pyproject.toml.

  Returns:
    Name and version.
  """
  data = tomllib.loads((ROOT / 'pyproject.toml').read_text(encoding='utf-8'))
  return str(data['project']['name']), str(data['project']['version'])


def locked_version(name: str) -> str | None:
  """The version uv.lock records for the project itself, or None if it is not listed.

  Args:
    name: Name of the project.

  Returns:
    The version, or None.
  """
  data = tomllib.loads((ROOT / 'uv.lock').read_text(encoding='utf-8'))
  return next((str(p['version']) for p in data.get('package', []) if p.get('name') == name), None)


def code_version() -> str | None:
  """The literal assigned to `__version__` in backend/__init__.py, or None if there is none.

  Returns:
    The version, or None.
  """
  tree = ast.parse((ROOT / 'backend' / '__init__.py').read_text(encoding='utf-8'))
  for node in tree.body:
    if (
      isinstance(node, ast.Assign)
      and any(isinstance(target, ast.Name) and target.id == '__version__' for target in node.targets)
      and isinstance(node.value, ast.Constant)
    ):
      return str(node.value.value)
  return None


def main() -> int:
  """Compare the versions.

  Returns:
    0 when they all match, else 1.
  """
  name, expected = project()
  problems = []
  if (found := code_version()) != expected:
    problems.append(f'backend/__init__.py __version__ is {found!r}')
  if (locked := locked_version(name)) != expected:
    problems.append(f'uv.lock has {locked!r} (run `uv lock`)')
  if not problems:
    return 0
  sys.stderr.write(f'Version mismatch: pyproject.toml has {expected!r}, but ' + '; '.join(problems) + '\n')
  return 1


if __name__ == '__main__':
  sys.exit(main())
