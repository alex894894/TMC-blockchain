import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from abci.types import (
    RequestFinalizeBlock,
    RequestProcessProposal,
    RequestCommit,
    ProposalStatus,
    RequestInitChain,
    RequestPrepareProposal,
)
from abci.proto.tendermint.abci.types import CommitInfo
from abci.proto.google.protobuf.timestamp import Timestamp

from tmc_app import TMCApp
from tmc_storage import TMCStorage
from tmc_transaction import (
    generate_keypair,
    create_signed_transaction,
    create_signed_registration_transaction,
    encode_transaction,
)
from abci.types import RequestCheckTx
from tmc_transaction import create_signed_mint_transaction

from tmc_constants import MAX_INTEGER, MAX_SUPPLY_MINOR

class TestTMCApp(unittest.IsolatedAsyncioTestCase):

    async def asyncSetUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_tmc.db"

        self.storage = TMCStorage(self.db_path)

        self.sender_private_key, sender_public_key = generate_keypair()
        _, recipient_public_key = generate_keypair()

        self.sender = self.storage.register_account(
            sender_public_key,
            initial_balance_minor=1000,
        )
        self.recipient = self.storage.register_account(
            recipient_public_key,
            initial_balance_minor=0,
        )

        self.app = TMCApp(storage=self.storage)

    async def asyncTearDown(self):
        self.temp_dir.cleanup()

    def make_finalize_request(self, height, txs):
        return RequestFinalizeBlock(
            decided_last_commit=CommitInfo(),
            hash=b"",
            height=height,
            time=Timestamp(seconds=0, nanos=0),
            next_validators_hash=b"",
            proposer_address=b"",
            txs=txs,
        )

    def make_process_proposal_request(self, height, txs):
        return RequestProcessProposal(
            proposed_last_commit=CommitInfo(),
            hash=b"",
            height=height,
            time=Timestamp(seconds=0, nanos=0),
            next_validators_hash=b"",
            proposer_address=b"",
            txs=txs,
        )

    async def test_finalize_block_does_not_save_before_commit(self):
        tx = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=100,
            nonce=1,
        )

        response = await self.app.finalize_block(
            self.make_finalize_request(
                height=1,
                txs=[encode_transaction(tx)],
            )
        )

        self.assertEqual(len(response.tx_results), 1)
        self.assertEqual(response.tx_results[0].code, 0)

        sender = self.storage.get_account(self.sender)
        recipient = self.storage.get_account(self.recipient)

        self.assertEqual(sender["balance_minor"], 1000)
        self.assertEqual(recipient["balance_minor"], 0)

    async def test_commit_saves_balances_and_block_height(self):
        tx = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=100,
            nonce=1,
        )

        await self.app.finalize_block(
            self.make_finalize_request(
                height=1,
                txs=[encode_transaction(tx)],
            )
        )
        await self.app.commit(RequestCommit())

        sender = self.storage.get_account(self.sender)
        recipient = self.storage.get_account(self.recipient)
        chain_state = self.storage.get_chain_state()

        self.assertEqual(sender["balance_minor"], 900)
        self.assertEqual(sender["nonce"], 1)
        self.assertEqual(recipient["balance_minor"], 100)
        self.assertEqual(chain_state["height"], 1)
        self.assertTrue(chain_state["app_hash"])

    async def test_restart_restores_committed_state(self):
        tx = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=100,
            nonce=1,
        )

        await self.app.finalize_block(
            self.make_finalize_request(
                height=1,
                txs=[encode_transaction(tx)],
            )
        )
        await self.app.commit(RequestCommit())

        restarted_storage = TMCStorage(self.db_path)
        restarted_app = TMCApp(storage=restarted_storage)

        self.assertEqual(restarted_app.height, 1)
        self.assertEqual(
            restarted_app.app_hash.hex(),
            self.app.app_hash.hex(),
        )
        self.assertEqual(
            restarted_storage.get_account(self.sender)["balance_minor"],
            900,
        )

        restored_sender = restarted_storage.get_account(self.sender)
        restored_recipient = restarted_storage.get_account(self.recipient)

        self.assertEqual(restored_sender["balance_minor"], 900)
        self.assertEqual(restored_sender["nonce"], 1)
        self.assertEqual(restored_recipient["balance_minor"], 100)

    async def test_invalid_transaction_does_not_change_balances(self):
        tx = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=2000,
            nonce=1,
        )

        response = await self.app.finalize_block(
            self.make_finalize_request(
                height=1,
                txs=[encode_transaction(tx)],
            )
        )

        self.assertEqual(response.tx_results[0].code, 1)

        sender = self.storage.get_account(self.sender)
        recipient = self.storage.get_account(self.recipient)

        self.assertEqual(sender["balance_minor"], 1000)
        self.assertEqual(sender["nonce"], 0)
        self.assertEqual(recipient["balance_minor"], 0)

    async def test_process_proposal_accepts_valid_transaction(self):
        tx = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=100,
            nonce=1,
        )

        response = await self.app.process_proposal(
            self.make_process_proposal_request(
                height=1,
                txs=[encode_transaction(tx)],
            )
        )

        self.assertEqual(response.status, ProposalStatus.ACCEPT)

        sender = self.storage.get_account(self.sender)
        recipient = self.storage.get_account(self.recipient)

        self.assertEqual(sender["balance_minor"], 1000)
        self.assertEqual(recipient["balance_minor"], 0)

    async def test_process_proposal_rejects_invalid_transaction(self):
        tx = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=2000,
            nonce=1,
        )

        response = await self.app.process_proposal(
            self.make_process_proposal_request(
                height=1,
                txs=[encode_transaction(tx)],
            )
        )

        self.assertEqual(response.status, ProposalStatus.REJECT)

        sender = self.storage.get_account(self.sender)
        recipient = self.storage.get_account(self.recipient)

        self.assertEqual(sender["balance_minor"], 1000)
        self.assertEqual(recipient["balance_minor"], 0)

    
    async def test_finalize_block_rolls_back_all_transactions_on_error(self):
        # Birinji dogry, ikinji ýalňyş tranzaksiýany döretmek
        tx1 = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=100,
            nonce=1,
        )

        tx2 = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=2000,
            nonce=2,
        )

        response = await self.app.finalize_block(
            self.make_finalize_request(
                height=1,
                txs=[
                    encode_transaction(tx1),
                    encode_transaction(tx2),
                ],
            )
        )

        # Ähli tranzaksiýalaryň ýatyrylandygyny barlamak
        self.assertEqual(len(response.tx_results), 2)
        self.assertTrue(
            all(result.code != 0 for result in response.tx_results)
        )

        sender = self.storage.get_account(self.sender)
        recipient = self.storage.get_account(self.recipient)

        self.assertEqual(sender["balance_minor"], 1000)
        self.assertEqual(sender["nonce"], 0)
        self.assertEqual(recipient["balance_minor"], 0)

    async def test_check_tx_does_not_reserve_pending_nonce(self):
        # Bir iberiji üçin birmeňzeş nonce bilen iki tranzaksiýa döretmek
        tx1 = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=100,
            nonce=1,
        )

        tx2 = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=200,
            nonce=1,
        )

        response1 = await self.app.check_tx(
            RequestCheckTx(tx=encode_transaction(tx1))
        )

        response2 = await self.app.check_tx(
            RequestCheckTx(tx=encode_transaction(tx2))
        )

        # Häzirki ýagdaýda iki tranzaksiýanyň hem kabul edilýändigini barlamak
        self.assertEqual(response1.code, 0)
        self.assertEqual(response2.code, 0)
    
    async def test_process_proposal_rejects_duplicate_nonce(self):
        # Bir iberijiden birmeňzeş nonce bilen iki tranzaksiýa döretmek
        tx1 = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=100,
            nonce=1,
        )

        tx2 = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=200,
            nonce=1,
        )

        response = await self.app.process_proposal(
            self.make_process_proposal_request(
                height=1,
                txs=[
                    encode_transaction(tx1),
                    encode_transaction(tx2),
                ],
            )
        )

        # Gaýtalanýan nonce sebäpli teklibiň ret edilendigini barlamak
        self.assertEqual(response.status, ProposalStatus.REJECT)

        # Teklip barlananda hasaplaryň üýtgemändigini barlamak
        sender = self.storage.get_account(self.sender)
        recipient = self.storage.get_account(self.recipient)

        self.assertEqual(sender["balance_minor"], 1000)
        self.assertEqual(sender["nonce"], 0)
        self.assertEqual(recipient["balance_minor"], 0)
    
    async def test_prepare_proposal_preserves_transaction_order(self):
        # Iki sany dogry tranzaksiýa döretmek
        tx1 = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=100,
            nonce=1,
        )

        tx2 = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=200,
            nonce=2,
        )

        raw_tx1 = encode_transaction(tx1)
        raw_tx2 = encode_transaction(tx2)

        
        response = await self.app.prepare_proposal(
            RequestPrepareProposal(
                max_tx_bytes=1000000,
                txs=[raw_tx1, raw_tx2],
                local_last_commit=CommitInfo(),
                height=1,
                time=Timestamp(seconds=0, nanos=0),
                next_validators_hash=b"",
                proposer_address=b"",
            )
        )


        # Tranzaksiýalaryň sanyny we tertibini barlamak
        self.assertEqual(response.txs, [raw_tx1, raw_tx2])

    
    async def test_prepare_proposal_respects_max_tx_bytes(self):
        # Uly bolmadyk tranzaksiýa teklibini taýýarlamak
        tx1 = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=100,
            nonce=1,
        )

        tx2 = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=200,
            nonce=2,
        )

        raw_tx1 = encode_transaction(tx1)
        raw_tx2 = encode_transaction(tx2)

        # Diňe birinji tranzaksiýanyň ölçegine ýeterlik çäk bellemek
        response = await self.app.prepare_proposal(
            RequestPrepareProposal(
                max_tx_bytes=len(raw_tx1),
                txs=[raw_tx1, raw_tx2],
                local_last_commit=CommitInfo(),
                height=1,
                time=Timestamp(seconds=0, nanos=0),
                next_validators_hash=b"",
                proposer_address=b"",
            )
        )

        # Teklipde diňe birinji tranzaksiýanyň galmalydygyny barlamak
        self.assertEqual(response.txs, [raw_tx1])
    async def test_prepare_proposal_skips_invalid_transaction(self):
        # Nädogry tranzaksiýany geçirip, dogrusyny saýlamak
        invalid_tx = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=999999999,
            nonce=1,
        )
        valid_tx = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=100,
            nonce=1,
        )

        raw_invalid_tx = encode_transaction(invalid_tx)
        raw_valid_tx = encode_transaction(valid_tx)

        response = await self.app.prepare_proposal(
            RequestPrepareProposal(
                max_tx_bytes=len(raw_invalid_tx) + len(raw_valid_tx),
                txs=[raw_invalid_tx, raw_valid_tx],
                local_last_commit=CommitInfo(),
                height=1,
                time=Timestamp(seconds=0, nanos=0),
                next_validators_hash=b"",
                proposer_address=b"",
            )
        )

        self.assertEqual(response.txs, [raw_valid_tx])
    async def test_prepare_proposal_skips_duplicate_nonce(self):
        # Gaýtalanýan nonce bilen tranzaksiýany geçmek
        tx1 = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=100,
            nonce=1,
        )
        tx2 = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=200,
            nonce=1,
        )

        raw_tx1 = encode_transaction(tx1)
        raw_tx2 = encode_transaction(tx2)

        response = await self.app.prepare_proposal(
            RequestPrepareProposal(
                max_tx_bytes=len(raw_tx1) + len(raw_tx2),
                txs=[raw_tx1, raw_tx2],
                local_last_commit=CommitInfo(),
                height=1,
                time=Timestamp(seconds=0, nanos=0),
                next_validators_hash=b"",
                proposer_address=b"",
            )
        )

        self.assertEqual(response.txs, [raw_tx1])

    def test_apply_transaction_rejects_insufficient_balance(self):
        # Ýeterlik däl serişdeli tranzaksiýany ret etmek
        tx = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=999999999,
            nonce=1,
        )
        raw_tx = encode_transaction(tx)
        accounts = self.storage.get_all_accounts()

        with self.assertRaises(ValueError):
            self.app._apply_transaction(accounts, raw_tx)

    def test_apply_transaction_rejects_recipient_balance_overflow(self):
        # Alyjynyň balansyny iň ýokary çäge ýakynlaşdyrmak
        accounts = self.storage.get_all_accounts()
        accounts[self.recipient]["balance_minor"] = MAX_INTEGER - 50

        # Balansyň çäkden geçmegine sebäp bolýan tranzaksiýa
        tx = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=100,
            nonce=1,
        )

        raw_tx = encode_transaction(tx)

        # Tranzaksiýanyň ret edilmelidigini barlamak
        with self.assertRaises(ValueError):
            self.app._apply_transaction(accounts, raw_tx)

        # Ýalňyşlykdan soň iberijiniň balansynyň üýtgemändigini barlamak
        self.assertEqual(accounts[self.sender]["balance_minor"], 1000)

        # Alyjynyň balansynyň hem üýtgemändigini barlamak
        self.assertEqual(
            accounts[self.recipient]["balance_minor"],
            MAX_INTEGER - 50,
        )
    async def test_init_chain_saves_genesis_state(self):
        response = await self.app.init_chain(
            RequestInitChain(
                time=Timestamp(seconds=0, nanos=0),
                chain_id="tmc-test",
                consensus_params=None,
                validators=[],
            )
        )

        chain_state = self.storage.get_chain_state()
        expected_hash = self.app._state_hash(
            self.storage.get_all_accounts()
        )

        self.assertEqual(response.app_hash, expected_hash)
        self.assertEqual(chain_state["height"], 0)
        self.assertEqual(chain_state["app_hash"], expected_hash.hex())

        self.assertEqual(self.app.height, 0)
        self.assertEqual(self.app.app_hash, expected_hash)

    async def test_init_chain_does_not_overwrite_existing_state(self):
        existing_accounts = self.storage.get_all_accounts()
        existing_hash = self.app._state_hash(existing_accounts).hex()

        self.storage.save_committed_state(
            accounts=existing_accounts,
            height=0,
            app_hash=existing_hash,
        )

        # Bar bolan ýagdaýyň hash bahasyny ýatda saklamak
        saved_hash = self.storage.get_chain_state()["app_hash"]

        response = await self.app.init_chain(
            RequestInitChain(
                time=Timestamp(seconds=0, nanos=0),
                chain_id="tmc-test",
                consensus_params=None,
                validators=[],
            )
        )

        self.assertEqual(response.app_hash.hex(), saved_hash)
        self.assertEqual(
            self.storage.get_chain_state()["app_hash"],
            saved_hash,
        )
    
    async def test_restart_rejects_modified_balance(self):
        # Dogry ýagdaýyň hash bahasyny hasaplamak
        accounts = self.storage.get_all_accounts()
        correct_hash = self.app._state_hash(accounts)

        # Balansy üýtgetmek
        accounts[self.sender]["balance_minor"] = 500

        # Üýtgedilen ýagdaýy öňki hash bilen saklamak
        self.storage.save_committed_state(
            accounts=accounts,
            height=1,
            app_hash=correct_hash.hex(),
        )

        # Üýtgedilen ýagdaý bilen programmanyň işe başlamaly däldigini barlamak
        with self.assertRaises(ValueError):
            TMCApp(storage=TMCStorage(self.db_path))
    
    async def test_restart_rejects_invalid_app_hash(self):
        accounts = self.storage.get_all_accounts()

        self.storage.save_committed_state(
            accounts=accounts,
            height=1,
            app_hash="invalid-hash",
        )

        with self.assertRaises(ValueError):
            TMCApp(storage=TMCStorage(self.db_path))
    
    async def test_restart_rejects_missing_app_hash(self):
        accounts = self.storage.get_all_accounts()

        self.storage.save_committed_state(
            accounts=accounts,
            height=1,
            app_hash="",
        )

        with self.assertRaises(ValueError):
            TMCApp(storage=TMCStorage(self.db_path))


    async def prepare_pending_block(self):
        tx = create_signed_transaction(
            self.sender_private_key,
            self.recipient,
            amount_minor=100,
            nonce=1,
        )

        await self.app.finalize_block(
            self.make_finalize_request(
                height=1,
                txs=[encode_transaction(tx)],
            )
        )
    
    async def test_commit_failure_does_not_update_app_state(self):
        await self.prepare_pending_block()

        with patch.object(
            self.storage,
            "save_committed_state",
            side_effect=OSError("Database error"),
        ):
            with self.assertRaises(OSError):
                await self.app.commit(RequestCommit())

        self.assertEqual(self.app.height, 0)
        self.assertEqual(self.app.app_hash, b"")


    async def test_commit_failure_preserves_pending_state(self):
        await self.prepare_pending_block()

        pending_height = self.app.pending_height
        pending_hash = self.app.pending_hash
        pending_accounts = self.app.pending_accounts

        with patch.object(
            self.storage,
            "save_committed_state",
            side_effect=OSError("Database error"),
        ):
            with self.assertRaises(OSError):
                await self.app.commit(RequestCommit())

        self.assertEqual(self.app.pending_height, pending_height)
        self.assertEqual(self.app.pending_hash, pending_hash)
        self.assertEqual(self.app.pending_accounts, pending_accounts)


    async def test_commit_can_retry_after_storage_failure(self):
        await self.prepare_pending_block()

        with patch.object(
            self.storage,
            "save_committed_state",
            side_effect=OSError("Database error"),
        ):
            with self.assertRaises(OSError):
                await self.app.commit(RequestCommit())

        # Gaýtadan Commit ýerine ýetirmek
        await self.app.commit(RequestCommit())

        self.assertEqual(self.app.height, 1)
        self.assertEqual(self.app.pending_height, None)
        self.assertEqual(self.app.pending_hash, None)
        self.assertEqual(self.app.pending_accounts, None)

        sender = self.storage.get_account(self.sender)
        recipient = self.storage.get_account(self.recipient)

        self.assertEqual(sender["balance_minor"], 900)
        self.assertEqual(recipient["balance_minor"], 100)
    
    async def test_register_account_successfully(self):
        # Täze hasap üçin açar jübütini döretmek
        private_key, public_key = generate_keypair()

        # Hasaby hasaba alyş tranzaksiýasyny döretmek
        tx = create_signed_registration_transaction(private_key)
        raw_tx = encode_transaction(tx)

        # Tranzaksiýanyň kabul edilýändigini barlamak
        check_response = await self.app.check_tx(
            RequestCheckTx(tx=raw_tx)
        )
        self.assertEqual(check_response.code, 0)

        # Tranzaksiýany blokda ýerine ýetirmek
        response = await self.app.finalize_block(
            self.make_finalize_request(
                height=1,
                txs=[raw_tx],
            )
        )

        self.assertEqual(response.tx_results[0].code, 0)

        address = tx["address"]

        # Commit edilmezden öň hasabyň bazada ýokdugyny barlamak
        self.assertIsNone(self.storage.get_account(address))

        # Bloky saklamak
        await self.app.commit(RequestCommit())

        # Hasabyň döredilendigini barlamak
        account = self.storage.get_account(address)

        self.assertIsNotNone(account)
        self.assertEqual(account["address"], address)
        self.assertEqual(account["balance_minor"], 0)
        self.assertEqual(account["nonce"], 0)
        self.assertEqual(account["public_key"], public_key.hex())

    async def test_register_account_rejects_invalid_signature(self):
        # Täze hasap üçin açar jübütini döretmek
        private_key, _ = generate_keypair()

        tx = create_signed_registration_transaction(private_key)

        # Gol çekişi nädogry etmek
        tx["signature"] = "00" * 64
        raw_tx = encode_transaction(tx)

        response = await self.app.check_tx(
            RequestCheckTx(tx=raw_tx)
        )

        self.assertNotEqual(response.code, 0)

    async def test_register_account_rejects_duplicate_address(self):
        # Täze hasap üçin açar jübütini döretmek
        private_key, _ = generate_keypair()

        tx = create_signed_registration_transaction(private_key)
        raw_tx = encode_transaction(tx)

        accounts = self.storage.get_all_accounts()

        # Birinji hasaba alşy ýerine ýetirmek
        self.app._apply_transaction(accounts, raw_tx)

        # Şol bir adres bilen gaýtadan hasaba alşy ret etmek
        with self.assertRaises(ValueError):
            self.app._apply_transaction(accounts, raw_tx)

    async def test_registered_account_survives_restart(self):
        # Täze hasap döretmek
        private_key, _ = generate_keypair()
        tx = create_signed_registration_transaction(private_key)

        await self.app.finalize_block(
            self.make_finalize_request(
                height=1,
                txs=[encode_transaction(tx)],
            )
        )

        await self.app.commit(RequestCommit())

        # Programmany täzeden işe girizmek
        restarted_storage = TMCStorage(self.db_path)
        restarted_app = TMCApp(storage=restarted_storage)

        # Hasabyň dikeldilendigini barlamak
        account = restarted_storage.get_account(tx["address"])

        self.assertIsNotNone(account)
        self.assertEqual(account["balance_minor"], 0)
        self.assertEqual(account["nonce"], 0)
        self.assertEqual(restarted_app.height, 1)
    
    async def test_mint_transaction_successfully(self):
        # Emitentiň açar jübütini döretmek
        issuer_private_key, issuer_public_key = generate_keypair()

        self.app.issuer_public_key = issuer_public_key

        # TMC çykarmak üçin tranzaksiýa döretmek
        tx = create_signed_mint_transaction(
            issuer_private_key,
            recipient=self.recipient,
            amount_minor=50000,
            nonce=1,
        )

        raw_tx = encode_transaction(tx)

        # Tranzaksiýany barlamak
        check_response = await self.app.check_tx(
            RequestCheckTx(tx=raw_tx)
        )

        self.assertEqual(check_response.code, 0)

        # Blokda ýerine ýetirmek
        finalize_response = await self.app.finalize_block(
            self.make_finalize_request(
                self.app.height + 1,
                [raw_tx],
            )
        )

        self.assertEqual(finalize_response.tx_results[0].code, 0)

        # Üýtgeşmeleri saklamak
        await self.app.commit(RequestCommit())

        account = self.storage.get_account(self.recipient)
        self.assertEqual(account["balance_minor"], 50000)

        chain_state = self.storage.get_chain_state()
        self.assertEqual(chain_state["issuer_nonce"], 1)

        # Programmany täzeden işe girizip ýagdaýy barlamak.
        restarted_app = TMCApp(storage=self.storage)

        restarted_account = self.storage.get_account(self.recipient)
        restarted_state = self.storage.get_chain_state()

        self.assertEqual(
            restarted_account["balance_minor"],
            50000,
        )

        self.assertEqual(
            restarted_state["issuer_nonce"],
            1,
        )

        self.assertEqual(
            restarted_app.height,
            self.app.height,
        )

    async def test_mint_rejected_without_configured_issuer(self):
        # Emitentiň açary sazlanmadyk ýagdaýynda emissiýany ret etmek.
        issuer_private_key, _ = generate_keypair()

        self.app.issuer_public_key = None

        tx = create_signed_mint_transaction(
            issuer_private_key,
            recipient=self.recipient,
            amount_minor=50000,
            nonce=1,
        )

        raw_tx = encode_transaction(tx)

        response = await self.app.check_tx(
            RequestCheckTx(tx=raw_tx)
        )

        self.assertNotEqual(response.code, 0)
    
    async def test_mint_rejected_with_wrong_issuer_key(self):
        # Yalňyş emitent açary bilen emissiýany ret etmek.
        trusted_private_key, trusted_public_key = generate_keypair()
        attacker_private_key, _ = generate_keypair()

        self.app.issuer_public_key = trusted_public_key

        tx = create_signed_mint_transaction(
            attacker_private_key,
            recipient=self.recipient,
            amount_minor=50000,
            nonce=1,
        )

        raw_tx = encode_transaction(tx)

        response = await self.app.check_tx(
            RequestCheckTx(tx=raw_tx)
        )

        self.assertNotEqual(response.code, 0)
    
    async def test_mint_rejected_after_nonce_replay(self):
        # Öň ulanylan nonce bilen gaýtadan emissiýa etmegi ret etmek.
        issuer_private_key, issuer_public_key = generate_keypair()

        self.app.issuer_public_key = issuer_public_key

        tx = create_signed_mint_transaction(
            issuer_private_key,
            recipient=self.recipient,
            amount_minor=50000,
            nonce=1,
        )

        raw_tx = encode_transaction(tx)

        # Birinji gezek tranzaksiýany barlamak.
        check_response = await self.app.check_tx(
            RequestCheckTx(tx=raw_tx)
        )
        self.assertEqual(check_response.code, 0)

        # Tranzaksiýany bloka goşmak.
        finalize_response = await self.app.finalize_block(
            self.make_finalize_request(
                self.app.height + 1,
                [raw_tx],
            )
        )

        self.assertEqual(finalize_response.tx_results[0].code, 0)

        # Üýtgeşmeleri maglumatlar bazasyna ýazmak.
        await self.app.commit(RequestCommit())

        # Şol bir tranzaksiýany ikinji gezek ibermek.
        replay_response = await self.app.check_tx(
            RequestCheckTx(tx=raw_tx)
        )

        self.assertNotEqual(replay_response.code, 0)

    async def test_mint_rejected_for_unknown_recipient(self):
        # Hasaba alynmadyk alyja TMC ibermegi ret etmek.
        issuer_private_key, issuer_public_key = generate_keypair()

        self.app.issuer_public_key = issuer_public_key

        tx = create_signed_mint_transaction(
            issuer_private_key,
            recipient="tmc_" + "a" * 40,
            amount_minor=50000,
            nonce=1,
        )

        raw_tx = encode_transaction(tx)

        response = await self.app.check_tx(
            RequestCheckTx(tx=raw_tx)
        )

        self.assertNotEqual(response.code, 0)
    
    async def test_mint_rejected_on_balance_overflow(self):
        # Balansyň rugsat edilen iň ýokary çäginden geçmegini ret etmek.
        issuer_private_key, issuer_public_key = generate_keypair()

        self.app.issuer_public_key = issuer_public_key

        # Alyjynyň balansyny iň ýokary çäge ýetirmek.
        accounts = self.storage.get_all_accounts()
        accounts[self.recipient]["balance_minor"] = MAX_INTEGER

        self.storage.save_committed_state(
            accounts=accounts,
            height=self.app.height,
            app_hash="0" * 64,
            issuer_nonce=0,
        )

        # Balansdan artyk 1 birlik çykarmaga synanyşmak.
        tx = create_signed_mint_transaction(
            issuer_private_key,
            recipient=self.recipient,
            amount_minor=1,
            nonce=1,
        )

        raw_tx = encode_transaction(tx)

        response = await self.app.check_tx(
            RequestCheckTx(tx=raw_tx)
        )

        self.assertNotEqual(response.code, 0)

        # Balansyň üýtgemändigini barlamak.
        account = self.storage.get_account(self.recipient)
        self.assertEqual(account["balance_minor"], MAX_INTEGER)
    

    async def test_mint_succeeds_below_max_supply(self):
        # Emitentiň açar jübütini döretmek
        issuer_private_key, issuer_public_key = generate_keypair()
        self.app.issuer_public_key = issuer_public_key

        # Iň ýokary çäkden az mukdarda TMC çykarmak
        tx = create_signed_mint_transaction(
            issuer_private_key,
            recipient=self.recipient,
            amount_minor=50000,
            nonce=1,
        )

        response = await self.app.finalize_block(
            self.make_finalize_request(
                height=1,
                txs=[encode_transaction(tx)],
            )
        )

        self.assertEqual(response.tx_results[0].code, 0)

        await self.app.commit(RequestCommit())

        accounts = self.storage.get_all_accounts()
        total_supply = sum(
            account["balance_minor"]
            for account in accounts.values()
        )

        self.assertEqual(total_supply, 51000)
        self.assertLessEqual(total_supply, MAX_SUPPLY_MINOR)

    async def test_mint_succeeds_at_exact_max_supply(self):
        # Emitentiň açar jübütini döretmek
        issuer_private_key, issuer_public_key = generate_keypair()
        self.app.issuer_public_key = issuer_public_key

        # Umumy emissiýany takyk iň ýokary çäge ýetirmek
        amount = MAX_SUPPLY_MINOR - 1000

        tx = create_signed_mint_transaction(
            issuer_private_key,
            recipient=self.recipient,
            amount_minor=amount,
            nonce=1,
        )

        response = await self.app.finalize_block(
            self.make_finalize_request(
                height=1,
                txs=[encode_transaction(tx)],
            )
        )

        self.assertEqual(response.tx_results[0].code, 0)

        await self.app.commit(RequestCommit())

        accounts = self.storage.get_all_accounts()
        total_supply = sum(
            account["balance_minor"]
            for account in accounts.values()
        )

        self.assertEqual(total_supply, MAX_SUPPLY_MINOR)

    async def test_mint_rejected_above_max_supply(self):
        # Emitentiň açar jübütini döretmek
        issuer_private_key, issuer_public_key = generate_keypair()
        self.app.issuer_public_key = issuer_public_key

        # Iň ýokary çäkden bir birlik artyk çykarmaga synanyşmak
        amount = MAX_SUPPLY_MINOR - 999

        tx = create_signed_mint_transaction(
            issuer_private_key,
            recipient=self.recipient,
            amount_minor=amount,
            nonce=1,
        )

        raw_tx = encode_transaction(tx)

        response = await self.app.check_tx(
            RequestCheckTx(tx=raw_tx)
        )

        self.assertNotEqual(response.code, 0)

        # Ret edilen emissiýadan soň balanslaryň üýtgemändigini barlamak
        sender = self.storage.get_account(self.sender)
        recipient = self.storage.get_account(self.recipient)

        self.assertEqual(sender["balance_minor"], 1000)
        self.assertEqual(recipient["balance_minor"], 0)

        accounts = self.storage.get_all_accounts()
        total_supply = sum(
            account["balance_minor"]
            for account in accounts.values()
        )

        self.assertEqual(total_supply, 1000)
    

    
    async def test_finalize_block_rejects_mint_above_max_supply_without_state_change(self):
        # Emitentiň açar jübütini döretmek
        issuer_private_key, issuer_public_key = generate_keypair()
        self.app.issuer_public_key = issuer_public_key

        # Başlangyç ýagdaýyny almak
        accounts_before = self.storage.get_all_accounts()
        chain_state_before = self.storage.get_chain_state()

        recipient_before = accounts_before[self.recipient]["balance_minor"]

        total_supply_before = sum(
            account["balance_minor"]
            for account in accounts_before.values()
        )

        issuer_nonce_before = chain_state_before["issuer_nonce"]

        # Iň ýokary çäkden 1 kiçi birlik köp çykarmaga synanyşmak
        amount = MAX_SUPPLY_MINOR - total_supply_before + 1

        tx = create_signed_mint_transaction(
            issuer_private_key,
            recipient=self.recipient,
            amount_minor=amount,
            nonce=issuer_nonce_before + 1,
        )

        raw_tx = encode_transaction(tx)

        # Nädogry mint tranzaksiýasy bilen bloky tamamlamak
        response = await self.app.finalize_block(
            self.make_finalize_request(
                height=self.app.height + 1,
                txs=[raw_tx],
            )
        )

        # Tranzaksiýanyň ret edilendigini barlamak
        self.assertEqual(len(response.tx_results), 1)
        self.assertNotEqual(response.tx_results[0].code, 0)

        # Wagtlaýyn ýagdaýyň üýtgemändigini barlamak
        self.assertEqual(self.app.pending_accounts, accounts_before)
        self.assertEqual(
            self.app.pending_issuer_nonce,
            issuer_nonce_before,
        )

        # Bloky Commit etmek
        await self.app.commit(RequestCommit())

        accounts_after = self.storage.get_all_accounts()
        chain_state_after = self.storage.get_chain_state()

        recipient_after = accounts_after[self.recipient]["balance_minor"]

        total_supply_after = sum(
            account["balance_minor"]
            for account in accounts_after.values()
        )

        # Balanslaryň we umumy emissiýanyň üýtgemändigini barlamak
        self.assertEqual(recipient_after, recipient_before)
        self.assertEqual(total_supply_after, total_supply_before)

        # Emitentiň nonce bahasynyň üýtgemändigini barlamak
        self.assertEqual(
            chain_state_after["issuer_nonce"],
            issuer_nonce_before,
        )



if __name__ == "__main__":
    unittest.main()
