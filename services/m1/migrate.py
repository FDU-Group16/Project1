"""Apply the M1 schema migrations with python -m services.m1.migrate."""

from services.m1.core import migrate


if __name__ == "__main__":
    migrate()
