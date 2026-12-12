"""Provision local accounts from the console on the application host."""
import argparse
from getpass import getpass

from .database import WorkError, create_account, database_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["supervisor", "reviewer"])
    parser.add_argument("username")
    args = parser.parse_args()
    path = database_path()
    print(f"Database {path.resolve()}")
    password = getpass("Password (at least 12 characters): ")
    if password != getpass("Confirm password: "):
        parser.error("Passwords differ.")
    try:
        create_account(path, args.username, args.role, password)
    except WorkError as error:
        parser.error(str(error))
    print(f"Created {args.role} account for {args.username}.")


if __name__ == "__main__":
    main()
