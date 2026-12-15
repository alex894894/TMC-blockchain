
import hashlib
import json
import sqlite3
import shutil
from pathlib import Path
from datetime import datetime


ROOT = Path(__file__).resolve().parent

BACKUP_DIR = (
    ROOT
    / "backups"
    / "pre_governance_upgrade_20261215"
)

VALIDATORS = {
    "validator1": ROOT / "data" / "validator1" / "tmc1.db",
    "validator2": ROOT / "data" / "validator2" / "tmc2.db",
    "validator3": ROOT / "data" / "validator3" / "tmc3.db",
    "validator4": ROOT / "data" / "validator4" / "tmc4.db",
}


def sha256_file(path):
    digest = hashlib.sha256()

    with open(path, "rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)

    return digest.hexdigest()


def backup_database(name, source, destination):
    if not source.exists():
        raise FileNotFoundError(f"Database not found: {source}")

    source_connection = sqlite3.connect(str(source))
    destination_connection = sqlite3.connect(str(destination))

    try:
        # SQLite Backup API: consistent backup even with WAL.
        source_connection.backup(destination_connection)

        integrity = destination_connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        if integrity != "ok":
            raise RuntimeError(
                f"{name}: database integrity check failed: {integrity}"
            )

        state = destination_connection.execute(
            """
            SELECT height, app_hash, issuer_nonce, governance_nonce
            FROM chain_state
            WHERE id = 1
            """
        ).fetchone()

        account_count = destination_connection.execute(
            "SELECT COUNT(*) FROM accounts"
        ).fetchone()[0]

        total_balance = destination_connection.execute(
            "SELECT COALESCE(SUM(balance_minor), 0) FROM accounts"
        ).fetchone()[0]

        columns = {
            row[1]
            for row in destination_connection.execute(
                "PRAGMA table_info(accounts)"
            ).fetchall()
        }

        frozen_count = (
            destination_connection.execute(
                "SELECT COUNT(*) FROM accounts WHERE frozen = 1"
            ).fetchone()[0]
            if "frozen" in columns
            else 0
        )

        return {
            "validator": name,
            "source": str(source),
            "backup": str(destination),
            "integrity": integrity,
            "height": state[0],
            "app_hash": state[1],
            "issuer_nonce": state[2],
            "governance_nonce": (
                state[3]
                if state and len(state) > 3
                else None
            ),
            "accounts": account_count,
            "total_balance_minor": total_balance,
            "frozen_accounts": frozen_count,
            "backup_sha256": sha256_file(destination),
        }

    finally:
        destination_connection.close()
        source_connection.close()


def main():
    BACKUP_DIR.mkdir(parents=True, exist_ok=False)

    results = []

    for name, source in VALIDATORS.items():
        destination = BACKUP_DIR / f"{name}.db"

        print(f"\nBacking up {name}...")

        result = backup_database(
            name,
            source,
            destination,
        )

        results.append(result)

        print("[OK] Backup created")
        print("Height:", result["height"])
        print("Accounts:", result["accounts"])
        print("App hash:", result["app_hash"])
        print("Integrity:", result["integrity"])

    # Проверяем, что все валидаторы имеют одинаковое состояние.
    heights = {item["height"] for item in results}
    hashes = {item["app_hash"] for item in results}
    balances = {item["total_balance_minor"] for item in results}

    if len(heights) != 1 or len(hashes) != 1 or len(balances) != 1:
        raise RuntimeError(
            "Validator databases are inconsistent. "
            "Do not continue with the upgrade."
        )

    compose_file = ROOT / "docker-compose.yml"

    if compose_file.exists():
        shutil.copy2(
            compose_file,
            BACKUP_DIR / "docker-compose.yml",
        )

    manifest = {
        "created_at": datetime.now().astimezone().isoformat(),
        "validators": results,
        "consistency_check": "PASSED",
    }

    manifest_path = BACKUP_DIR / "manifest.json"

    manifest_path.write_text(
        json.dumps(manifest, indent=4),
        encoding="utf-8",
    )

    print("\n=== BACKUP COMPLETED ===")
    print("Location:", BACKUP_DIR)
    print("All four validators have matching state.")
    print("Manifest:", manifest_path)


if __name__ == "__main__":
    main()
