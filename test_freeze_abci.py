
import asyncio
import os
import tempfile

from abci.types import (
    RequestCheckTx,
    RequestPrepareProposal,
    RequestProcessProposal,
    RequestFinalizeBlock,
    RequestCommit,
    ExtendedCommitInfo,
    CommitInfo,
    Timestamp,
    ProposalStatus,
)

from tmc_storage import TMCStorage
from tmc_app import TMCApp
from tmc_transaction import (
    generate_keypair,
    address_from_public_key,
    create_signed_freeze_transaction,
    create_signed_unfreeze_transaction,
    create_signed_transaction,
    encode_transaction,
)


def check(condition, message):
    if not condition:
        raise AssertionError(message)

    print(f"[OK] {message}")


def make_prepare_request(raw_tx, height):
    return RequestPrepareProposal(
        max_tx_bytes=1_000_000,
        local_last_commit=ExtendedCommitInfo(),
        height=height,
        time=Timestamp(),
        next_validators_hash=b"",
        proposer_address=b"",
        txs=[raw_tx],
    )


def make_process_request(raw_tx, height):
    return RequestProcessProposal(
        proposed_last_commit=CommitInfo(),
        hash=b"",
        height=height,
        time=Timestamp(),
        next_validators_hash=b"",
        proposer_address=b"",
        txs=[raw_tx],
    )


def make_finalize_request(raw_tx, height):
    return RequestFinalizeBlock(
        decided_last_commit=CommitInfo(),
        hash=b"",
        height=height,
        time=Timestamp(),
        next_validators_hash=b"",
        proposer_address=b"",
        txs=[raw_tx],
    )


async def main():
    print("\n=== TMC ABCI ACCOUNT FREEZE TEST ===\n")

    old_governance_key = os.environ.get(
        "TMC_GOVERNANCE_PUBLIC_KEY"
    )

    try:
        with tempfile.TemporaryDirectory() as temp_dir:

            db_path = os.path.join(
                temp_dir,
                "test_freeze_abci.db",
            )

            # 1. Test açarlaryny döretmek
            owner_private, owner_public = generate_keypair()
            receiver_private, receiver_public = generate_keypair()
            governance_private, governance_public = generate_keypair()

            os.environ["TMC_GOVERNANCE_PUBLIC_KEY"] = (
                governance_public.hex()
            )

            owner_address = address_from_public_key(owner_public)
            receiver_address = address_from_public_key(receiver_public)

            # 2. Wagtlaýyn maglumatlar bazasyny taýýarlamak
            storage = TMCStorage(db_path=db_path)

            storage.create_account(
                owner_address,
                balance_minor=10000,
                public_key=owner_public.hex(),
            )

            storage.create_account(
                receiver_address,
                balance_minor=0,
                public_key=receiver_public.hex(),
            )

            app = TMCApp(storage=storage)

            check(
                app.height == 0,
                "ABCI application initialized at height 0",
            )

            # 3. Freeze tranzaksiýasyny döretmek
            freeze_tx = create_signed_freeze_transaction(
                governance_private,
                owner_address,
                "Test: compromised wallet",
                nonce=1,
            )

            raw_freeze_tx = encode_transaction(freeze_tx)

            # 4. CheckTx
            check_result = await app.check_tx(
                RequestCheckTx(tx=raw_freeze_tx)
            )

            check(
                check_result.code == 0,
                "Freeze transaction accepted by CheckTx",
            )

            # 5. PrepareProposal
            prepare_result = await app.prepare_proposal(
                make_prepare_request(raw_freeze_tx, 1)
            )

            check(
                prepare_result.txs == [raw_freeze_tx],
                "Freeze transaction included in PrepareProposal",
            )

            # 6. ProcessProposal
            process_result = await app.process_proposal(
                make_process_request(raw_freeze_tx, 1)
            )

            check(
                process_result.status == ProposalStatus.ACCEPT,
                "Block accepted by ProcessProposal",
            )

            # 7. FinalizeBlock
            finalize_result = await app.finalize_block(
                make_finalize_request(raw_freeze_tx, 1)
            )

            check(
                len(finalize_result.tx_results) == 1
                and finalize_result.tx_results[0].code == 0,
                "Freeze transaction executed by FinalizeBlock",
            )

            check(
                app.pending_accounts[owner_address]["frozen"] == 1,
                "Pending state contains frozen account",
            )

            # Commit öňünden SQLite üýtgemändigini barlamak
            saved_before_commit = storage.get_account(owner_address)

            check(
                saved_before_commit["frozen"] == 0,
                "SQLite unchanged before Commit",
            )

            # 8. Commit
            await app.commit(RequestCommit())

            saved_after_commit = storage.get_account(owner_address)

            check(
                saved_after_commit["frozen"] == 1,
                "Frozen state saved by Commit",
            )

            check(
                app.height == 1,
                "Block height updated to 1",
            )

            check(
                app.governance_nonce == 1,
                "Governance nonce updated to 1",
            )

            # 9. CheckTx arkaly doňdurylan hasapdan transfer synanyşygy
            transfer_tx = create_signed_transaction(
                owner_private,
                receiver_address,
                amount_minor=100,
                nonce=1,
            )

            transfer_result = await app.check_tx(
                RequestCheckTx(
                    tx=encode_transaction(transfer_tx)
                )
            )

            check(
                transfer_result.code != 0,
                "Outgoing transfer rejected for frozen account",
            )

            # 10. Programmany täzeden açmak
            restored_app = TMCApp(
                storage=TMCStorage(db_path=db_path)
            )

            check(
                restored_app.height == 1,
                "Application restored block height",
            )

            check(
                restored_app.storage.get_account(
                    owner_address
                )["frozen"] == 1,
                "Frozen state restored after restart",
            )

            check(
                restored_app.app_hash == app.app_hash,
                "Application hash verified after restart",
            )

            # 11. Unfreeze tranzaksiýasyny döretmek
            unfreeze_tx = create_signed_unfreeze_transaction(
                governance_private,
                owner_address,
                "Test: account recovery",
                nonce=2,
            )

            raw_unfreeze_tx = encode_transaction(unfreeze_tx)

            unfreeze_check = await restored_app.check_tx(
                RequestCheckTx(tx=raw_unfreeze_tx)
            )

            check(
                unfreeze_check.code == 0,
                "Unfreeze transaction accepted by CheckTx",
            )

            # 12. Unfreeze üçin ABCI blok sikli
            prepare_result = await restored_app.prepare_proposal(
                make_prepare_request(raw_unfreeze_tx, 2)
            )

            check(
                prepare_result.txs == [raw_unfreeze_tx],
                "Unfreeze transaction included in proposal",
            )

            process_result = await restored_app.process_proposal(
                make_process_request(raw_unfreeze_tx, 2)
            )

            check(
                process_result.status == ProposalStatus.ACCEPT,
                "Unfreeze block accepted by ProcessProposal",
            )

            finalize_result = await restored_app.finalize_block(
                make_finalize_request(raw_unfreeze_tx, 2)
            )

            check(
                finalize_result.tx_results[0].code == 0,
                "Unfreeze executed by FinalizeBlock",
            )

            await restored_app.commit(RequestCommit())

            check(
                restored_app.storage.get_account(
                    owner_address
                )["frozen"] == 0,
                "Account successfully unfrozen",
            )

            check(
                restored_app.governance_nonce == 2,
                "Governance nonce updated to 2",
            )

            # 13. Unfreeze-den soň transfer barlagy
            transfer_after_unfreeze = create_signed_transaction(
                owner_private,
                receiver_address,
                amount_minor=100,
                nonce=1,
            )

            transfer_after_result = await restored_app.check_tx(
                RequestCheckTx(
                    tx=encode_transaction(
                        transfer_after_unfreeze
                    )
                )
            )

            check(
                transfer_after_result.code == 0,
                "Transfer accepted after unfreezing",
            )

        print("\n=== ALL ABCI FREEZE TESTS PASSED ===")

    finally:
        if old_governance_key is None:
            os.environ.pop(
                "TMC_GOVERNANCE_PUBLIC_KEY",
                None,
            )
        else:
            os.environ["TMC_GOVERNANCE_PUBLIC_KEY"] = (
                old_governance_key
            )


if __name__ == "__main__":
    asyncio.run(main())
