
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

DATABASES = [
    BASE_DIR / "data/validator1/tmc1.db",
    BASE_DIR / "data/validator2/tmc2.db",
    BASE_DIR / "data/validator3/tmc3.db",
    BASE_DIR / "data/validator4/tmc4.db",
]


def inspect_database(path):
    connection = sqlite3.connect(
        f"file:{path.as_posix()}?mode=ro",
        uri=True
    )

    try:
        chain_columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(chain_state)"
            )
        }

        account_columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(accounts)"
            )
        }

        print(f"\n=== {path.parent.name} ===")
        print("chain_state columns:", sorted(chain_columns))
        print("accounts columns:", sorted(account_columns))

        required_chain = {
            "height", "app_hash", "issuer_nonce"
        }
        required_accounts = {
            "address", "balance_minor", "nonce",
            "public_key"
        }

        missing_chain = required_chain - chain_columns
        missing_accounts = required_accounts - account_columns

        if missing_chain or missing_accounts:
            print("[WARNING] Required columns are missing.")
            return None

        chain_fields = [
            "height", "app_hash", "issuer_nonce"
        ]

        if "governance_nonce" in chain_columns:
            chain_fields.append("governance_nonce")

        state = connection.execute(
            "SELECT " + ", ".join(chain_fields) +
            " FROM chain_state"
        ).fetchone()

        account_fields = [
            "COUNT(*)",
            "COALESCE(SUM(balance_minor), 0)"
        ]

        if "frozen" in account_columns:
            account_fields.append("COALESCE(SUM(frozen), 0)")

        accounts = connection.execute(
            "SELECT " + ", ".join(account_fields) +
            " FROM accounts"
        ).fetchone()

        result = {
            "height": state[0],
            "app_hash": state[1],
            "issuer_nonce": state[2],
            "governance_nonce": (
                state[3] if len(state) > 3 else "NOT MIGRATED"
            ),
            "accounts": accounts[0],
            "total_balance": accounts[1],
            "frozen_accounts": (
                accounts[2] if len(accounts) > 2 else "NOT MIGRATED"
            ),
        }

        for key, value in result.items():
            print(f"{key}: {value}")

        return result

    finally:
        connection.close()


def main():
    results = []

    for path in DATABASES:
        if not path.exists():
            print(f"\n[ERROR] Database not found: {path}")
            return

        results.append(inspect_database(path))

    print("\n=== CONSISTENCY CHECK ===")

    if any(result is None for result in results):
        print("[WARNING] Some database schemas need investigation.")
        return

    if all(result == results[0] for result in results):
        print("[OK] All four databases have identical state.")
    else:
        print("[WARNING] Database states differ.")
        print("Do not restart validators yet.")


if __name__ == "__main__":
    main()
