"""Upgrade the explicitly configured M2 database."""
from pathlib import Path
from alembic import command
from alembic.config import Config


def main():
    command.upgrade(Config(str(Path(__file__).with_name("alembic.ini"))), "head")


if __name__ == "__main__":
    main()
