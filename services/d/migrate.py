"""Apply the D schema migrations with python -m services.d.migrate."""

from pathlib import Path

from services.platform import Database


def migrate() -> None:
    Database("d").migrate(Path(__file__).parent / "migrations")


if __name__ == "__main__":
    migrate()
