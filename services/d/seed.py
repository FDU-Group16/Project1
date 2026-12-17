"""Dispatch D seeds with python -m services.d.seed [--profile prod|demo]."""

import argparse

from services.d.identity.seed import seed_identity
from services.d.master_data_seed import seed_rooms
from services.d.migrate import migrate
from services.platform import Database


def seed(profile: str = "demo") -> None:
    migrate()
    with Database("d").connection() as conn:
        seed_identity(conn, profile)
        seed_rooms(conn, profile)

    if profile == "demo":
        print("D-02 synthetic seed complete (stable demo-* IDs; existing/retired records preserved)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("prod", "demo"), default="demo")
    seed(parser.parse_args().profile)
