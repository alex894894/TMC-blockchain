
import os
import shutil
from pathlib import Path

from tmc_storage import TMCStorage
from tmc_app import TMCApp


def main():
    source = Path("data/validator1/tmc1.db")
    test_dir = Path("data/migration_test")
    test_db = test_dir / "tmc1_test.db"

    if not source.exists():
        raise FileNotFoundError(f"Database not found: {source}")

    test_dir.mkdir(parents=True, exist_ok=True)

    if test_db.exists():
        test_db.unlink()

    # Production DB-ni diňe nusgalamak.
    shutil.copy2(source, test_db)

    print("=== BEFORE MIGRATION ===")

    import sqlite3

    connection = sqlite3.connect(test_db)
    connection.row_factory = sqlite3.Row

    state_before = dict(connection.execute(
        "SELECT * FROM chain_state WHERE id = 1"
    ).fetchone())

    accounts_before = connection.execute(
        "SELECT COUNT(*) FROM accounts"
    ).fetchone()[0]

    connection.close()

    print("Height:", state_before["height"])
    print("App hash:", state_before["app_hash"])
    print("Issuer nonce:", state_before["issuer_nonce"])
    print("Accounts:", accounts_before)

    # Täze shemany diňe test nusgasyna geçirmek.
    storage = TMCStorage(db_path=test_db)

    print("\n=== AFTER MIGRATION ===")

    state_after = storage.get_chain_state()
    accounts = storage.get_all_accounts()

    frozen_count = sum(
        1 for account in accounts.values()
        if account.get("frozen", 0)
    )

    print("Height:", state_after["height"])
    print("App hash:", state_after["app_hash"])
    print("Issuer nonce:", state_after["issuer_nonce"])
    print("Governance nonce:", state_after["governance_nonce"])
    print("Accounts:", len(accounts))
    print("Frozen accounts:", frozen_count)

    # Täze TMCApp öňki App Hash-y barlap görýär.
    app = TMCApp(storage=storage)

    print("\n=== APP HASH VERIFICATION ===")
    print("[OK] TMCApp initialized successfully")
    print("[OK] Existing App Hash verified")
    print("[OK] Database migration successful")

    assert app.height == state_before["height"]
    assert app.app_hash.hex() == state_before["app_hash"]
    assert len(accounts) == accounts_before
    assert state_after["issuer_nonce"] == state_before["issuer_nonce"]
    assert state_after["governance_nonce"] == 0
    assert frozen_count == 0

    print("\n=== ALL MIGRATION TESTS PASSED ===")


if __name__ == "__main__":
    main()
