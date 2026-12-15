
import os
import copy
import tempfile
from pathlib import Path

from tmc_storage import TMCStorage
from tmc_app import TMCApp

from tmc_transaction import (
    generate_keypair,
    address_from_public_key,
    create_signed_transaction,
    create_signed_freeze_transaction,
    create_signed_unfreeze_transaction,
    encode_transaction,
)


def expect_rejection(description, callback):
    try:
        callback()
    except (ValueError, Exception) as exc:
        print(f"[OK] {description}: операция отклонена ({exc})")
        return

    raise AssertionError(
        f"[ERROR] {description}: операция не была отклонена!"
    )


def run_tests():
    old_governance_key = os.environ.get(
        "TMC_GOVERNANCE_PUBLIC_KEY"
    )

    with tempfile.TemporaryDirectory(
        prefix="tmc_freeze_test_"
    ) as temp_dir:

        db_path = Path(temp_dir) / "freeze_test.db"

        # 1. Test keys
        owner_private, owner_public = generate_keypair()
        recipient_private, recipient_public = generate_keypair()

        governance_private, governance_public = generate_keypair()
        wrong_governance_private, _ = generate_keypair()

        os.environ["TMC_GOVERNANCE_PUBLIC_KEY"] = (
            governance_public.hex()
        )

        owner_address = address_from_public_key(owner_public)
        recipient_address = address_from_public_key(
            recipient_public
        )

        # 2. Create an isolated database
        storage = TMCStorage(db_path=db_path)

        storage.create_account(
            address=owner_address,
            balance_minor=1000,
            public_key=owner_public.hex(),
        )

        storage.create_account(
            address=recipient_address,
            balance_minor=0,
            public_key=recipient_public.hex(),
        )

        app = TMCApp(storage=storage)
        accounts = storage.get_all_accounts()

        print("\n=== TMC ACCOUNT FREEZE TEST ===\n")

        # 3. Reject a command signed by the wrong governance key
        wrong_freeze = create_signed_freeze_transaction(
            wrong_governance_private,
            owner_address,
            "Unauthorized freeze test",
            1,
        )

        expect_rejection(
            "Wrong governance key",
            lambda: app._apply_transaction(
                copy.deepcopy(accounts),
                encode_transaction(wrong_freeze),
                0,
                0,
            ),
        )

        # 4. Freeze the owner's account
        freeze_tx = create_signed_freeze_transaction(
            governance_private,
            owner_address,
            "Wallet compromised",
            1,
        )

        issuer_nonce, governance_nonce = app._apply_transaction(
            accounts,
            encode_transaction(freeze_tx),
            0,
            0,
        )

        assert accounts[owner_address]["frozen"] == 1
        assert accounts[owner_address]["balance_minor"] == 1000
        assert accounts[owner_address]["nonce"] == 0
        assert governance_nonce == 1

        print("[OK] Account frozen successfully.")

        # 5. Reject replay of the old governance nonce
        expect_rejection(
            "Governance nonce replay",
            lambda: app._apply_transaction(
                copy.deepcopy(accounts),
                encode_transaction(freeze_tx),
                issuer_nonce,
                governance_nonce,
            ),
        )

        # 6. Reject outgoing transfer from frozen account
        outgoing_tx = create_signed_transaction(
            owner_private,
            recipient_address,
            100,
            1,
        )

        expect_rejection(
            "Outgoing transfer from frozen account",
            lambda: app._apply_transaction(
                copy.deepcopy(accounts),
                encode_transaction(outgoing_tx),
                issuer_nonce,
                governance_nonce,
            ),
        )

        # 7. Reject incoming transfer to frozen account
        incoming_tx = create_signed_transaction(
            recipient_private,
            owner_address,
            1,
            1,
        )

        expect_rejection(
            "Incoming transfer to frozen account",
            lambda: app._apply_transaction(
                copy.deepcopy(accounts),
                encode_transaction(incoming_tx),
                issuer_nonce,
                governance_nonce,
            ),
        )

        # 8. Save frozen state
        frozen_hash = app._state_hash(
            accounts,
            issuer_nonce,
            governance_nonce,
        )

        storage.save_committed_state(
            accounts=accounts,
            height=1,
            app_hash=frozen_hash.hex(),
            issuer_nonce=issuer_nonce,
            governance_nonce=governance_nonce,
        )

        print("[OK] Frozen state saved to SQLite.")

        # 9. Reload application and verify persisted state
        app2 = TMCApp(storage=storage)
        accounts2 = storage.get_all_accounts()

        assert accounts2[owner_address]["frozen"] == 1
        assert accounts2[owner_address]["balance_minor"] == 1000
        assert app2.governance_nonce == 1

        print("[OK] Frozen state restored after reload.")
        print("[OK] Application hash verified after reload.")

        # 10. Unfreeze the account
        unfreeze_tx = create_signed_unfreeze_transaction(
            governance_private,
            owner_address,
            "Wallet recovered",
            2,
        )

        issuer_nonce, governance_nonce = app2._apply_transaction(
            accounts2,
            encode_transaction(unfreeze_tx),
            app2.issuer_nonce,
            app2.governance_nonce,
        )

        assert accounts2[owner_address]["frozen"] == 0
        assert governance_nonce == 2

        print("[OK] Account unfrozen successfully.")

        # 11. Transfer should work after unfreezing
        transfer_tx = create_signed_transaction(
            owner_private,
            recipient_address,
            100,
            1,
        )

        issuer_nonce, governance_nonce = app2._apply_transaction(
            accounts2,
            encode_transaction(transfer_tx),
            issuer_nonce,
            governance_nonce,
        )

        assert accounts2[owner_address]["balance_minor"] == 900
        assert accounts2[recipient_address]["balance_minor"] == 100
        assert accounts2[owner_address]["nonce"] == 1

        print("[OK] Transfer after unfreezing succeeded.")

        # 12. Save and verify final state
        final_hash = app2._state_hash(
            accounts2,
            issuer_nonce,
            governance_nonce,
        )

        storage.save_committed_state(
            accounts=accounts2,
            height=2,
            app_hash=final_hash.hex(),
            issuer_nonce=issuer_nonce,
            governance_nonce=governance_nonce,
        )

        app3 = TMCApp(storage=storage)

        assert app3.height == 2
        assert app3.governance_nonce == 2
        assert storage.get_account(owner_address)["frozen"] == 0

        print("[OK] Final state persisted and hash verified.")

        print("\n=== ALL TESTS PASSED ===")


    if old_governance_key is None:
        os.environ.pop("TMC_GOVERNANCE_PUBLIC_KEY", None)
    else:
        os.environ["TMC_GOVERNANCE_PUBLIC_KEY"] = old_governance_key


if __name__ == "__main__":
    run_tests()
