
from .models import Wallet
from tmc_rpc_client import TMCRPCClient, TMCClientError

from tmc_transaction import (
    verify_transaction,
)


# CometBFT RPC klienti
_client = TMCRPCClient(
    rpc_url="http://127.0.0.1:26657",
    timeout=5,
)


def get_wallet_account(address):
    """
    TMC blokcheýninden gapjyk maglumatlaryny almak.
    """
    return _client.get_account(address)


def get_wallet_balance(address):
    """
    TMC gapjygynyň balansyny almak.
    """
    account = get_wallet_account(address)

    if account is None:
        return None

    return account["balance_minor"]


def get_network_status():
    """
    CometBFT torunyň ýagdaýyny almak.
    """
    return _client.get_status()


def get_chain_state():
    """
    TMC blokcheýniniň umumy ýagdaýyny almak.
    """
    return _client.get_chain_state()


def register_signed_wallet_on_blockchain(transaction):
    """
    Brauzerde gol çekilen tranzaksiýany barlap,
    TMC toruna ibermek.
    """

    if not isinstance(transaction, dict):
        raise ValueError("Nädogry tranzaksiýa maglumatlary.")

    if transaction.get("type") != "register_account":
        raise ValueError("Tranzaksiýanyň görnüşi nädogry.")

    if not verify_transaction(transaction):
        raise ValueError("Tranzaksiýanyň goly nädogry.")

    return _client.broadcast_transaction(transaction)

def submit_signed_transfer(wallet, transaction):
    """
    Brauzerde gol çekilen TMC transferini barlamak
    we CometBFT toruna ibermek.
    """

    if not isinstance(transaction, dict):
        raise ValueError("Tranzaksiýa maglumatlary nädogry.")

    if transaction.get("type") != "transfer":
        raise ValueError("Tranzaksiýanyň görnüşi nädogry.")

    if not verify_transaction(transaction):
        raise ValueError("Tranzaksiýanyň goly nädogry.")

    if transaction.get("sender") != wallet.address:
        raise ValueError("Iberijiniň salgysy gapjyga degişli däl.")

    if transaction.get("public_key", "").lower() != wallet.public_key.lower():
        raise ValueError("Public Key gapjyk maglumatlaryna gabat gelenok.")

    result = _client.broadcast_transaction(transaction)

    if result.get("code") != 0:
        raise ValueError(
            result.get("log") or "Tranzaksiýany tora ibermek başartmady."
        )

    return result

def sync_wallet_registration(wallet):
    """
    Gapjygyň TMC blokcheýninde hasaba alnandygyny barlamak.
    """

    if not wallet.address or not wallet.public_key:
        return None

    # 1. Ilki blokcheýnde hasaby barlamak.
    account = get_wallet_account(wallet.address)

    if account is not None:
        if account.get("public_key") != wallet.public_key:
            raise TMCClientError(
                "Blokcheýndäki açar gapjyk maglumatlaryna gabat gelenok."
            )

        if (
            wallet.registration_status
            != Wallet.RegistrationStatus.REGISTERED
        ):
            wallet.registration_status = (
                Wallet.RegistrationStatus.REGISTERED
            )
            wallet.save(update_fields=["registration_status"])

        return account

    # 2. Hasap ýok bolsa, saklanan tranzaksiýany barlamak.
    tx_hash = wallet.registration_tx_hash

    if not tx_hash:
        return None

    tx_data = _client.get_transaction(tx_hash)

    # 3. Tranzaksiýa entek tapylmady.
    if tx_data is None:
        return None

    # 4. Tranzaksiýanyň blokda ýerine ýetirilendigini barlamak.
    try:
        height = int(tx_data.get("height", 0))
        tx_result = tx_data.get("tx_result", {})
        tx_code = int(tx_result.get("code", -1))
    except (TypeError, ValueError, AttributeError):
        raise TMCClientError(
            "Tranzaksiýanyň jogaby nädogry formatda."
        )

    if height <= 0:
        return None

    # 5. Blokda ýerine ýetirilen tranzaksiýa ýalňyşlyk bilen tamamlandy.
    if tx_code != 0:
        wallet.registration_status = (
            Wallet.RegistrationStatus.FAILED
        )
        wallet.save(update_fields=["registration_status"])
        return None

    # 6. Tranzaksiýa üstünlikli, emma hasap entek görünmeýär.
    # Indiki barlagda hasaby täzeden gözläris.
    return None

def submit_signed_transfer(wallet, transaction):
    """
    Brauzerde gol çekilen TMC transferini barlap, tora ibermek.
    Private Key serwere geçirilmeýär.
    """

    if not isinstance(transaction, dict):
        raise ValueError("Tranzaksiýa maglumatlary nädogry.")

    if transaction.get("type") != "transfer":
        raise ValueError("Tranzaksiýanyň görnüşi nädogry.")

    if not verify_transaction(transaction):
        raise ValueError("Tranzaksiýanyň goly nädogry.")

    if transaction.get("sender") != wallet.address:
        raise ValueError("Iberijiniň salgysy gapjyga gabat gelenok.")

    if transaction.get("public_key", "").lower() != wallet.public_key.lower():
        raise ValueError("Public Key gapjyk maglumatlaryna gabat gelenok.")

    sender_account = get_wallet_account(wallet.address)

    if sender_account is None:
        raise ValueError("Iberijiniň blokçeýn hasaby tapylmady.")

    recipient_account = get_wallet_account(
        transaction.get("recipient")
    )

    if recipient_account is None:
        raise ValueError("Alyjynyň TMC gapjygy tapylmady.")

    expected_nonce = sender_account["nonce"] + 1

    if transaction.get("nonce") != expected_nonce:
        raise ValueError(
            f"Nonce nädogry. Garaşylýan baha: {expected_nonce}"
        )

    result = _client.broadcast_transaction(transaction)

    if result.get("code") != 0:
        raise ValueError(
            result.get("log") or "Tranzaksiýany tora ibermek başartmady."
        )

    return result