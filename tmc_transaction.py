import hashlib
import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from tmc_constants import MAX_INTEGER

DOMAIN = b"TMC-TRANSACTION-V1\x00"
REGISTER_DOMAIN = b"TMC-REGISTER-V1\x00"
MINT_DOMAIN = b"TMC-MINT-V1\x00"
GOVERNANCE_DOMAIN = b"TMC-GOVERNANCE-V1\x00"

def generate_keypair():
    """Create an Ed25519 private/public key pair."""
    private_key = Ed25519PrivateKey.generate()

    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )

    return private_key, public_key


def address_from_public_key(public_key):
    """Derive a prototype TMC address from a public key."""
    if not isinstance(public_key, bytes) or len(public_key) != 32:
        raise ValueError("Invalid Ed25519 public key")

    digest = hashlib.sha256(public_key).hexdigest()
    return "tmc_" + digest[:40]


def canonical_json(data):
    """Serialize transaction fields deterministically."""
    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")


def transaction_signing_bytes(transaction):
    """Tranzaksiýa üçin gol çekilýän maglumatlary taýýarlamak."""
    if transaction["type"] == "transfer":
        fields = {
            "type": transaction["type"],
            "sender": transaction["sender"],
            "recipient": transaction["recipient"],
            "amount_minor": transaction["amount_minor"],
            "nonce": transaction["nonce"],
            "public_key": transaction["public_key"],
        }

        return DOMAIN + canonical_json(fields)

    if transaction["type"] == "register_account":
        fields = {
            "type": transaction["type"],
            "address": transaction["address"],
            "public_key": transaction["public_key"],
        }

        return REGISTER_DOMAIN + canonical_json(fields)

    if transaction["type"] == "mint":
        fields = {
            "type": transaction["type"],
            "recipient": transaction["recipient"],
            "amount_minor": transaction["amount_minor"],
            "nonce": transaction["nonce"],
            "public_key": transaction["public_key"],
        }

        return MINT_DOMAIN + canonical_json(fields)

    if transaction["type"] in ("freeze_account", "unfreeze_account"):
        fields = {
            "type": transaction["type"],
            "address": transaction["address"],
            "reason": transaction["reason"],
            "nonce": transaction["nonce"],
            "public_key": transaction["public_key"],
        }

        return GOVERNANCE_DOMAIN + canonical_json(fields)

    raise ValueError("Tranzaksiýanyň görnüşi nädogry.")

def create_signed_transaction(
    private_key,
    recipient,
    amount_minor,
    nonce,
):
    """Create and sign a TMC transfer transaction."""
    if not isinstance(private_key, Ed25519PrivateKey):
        raise ValueError("Invalid private key")

    if not isinstance(recipient, str) or not recipient.strip():
        raise ValueError("Recipient must not be empty")

    if type(amount_minor) is not int or not 0 < amount_minor <= MAX_INTEGER:
        raise ValueError("Töleg möçberi nädogry.")

    if type(nonce) is not int or not 0 < nonce <= MAX_INTEGER:
        raise ValueError("Nonce bahasy nädogry.")

    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )

    transaction = {
        "type": "transfer",
        "sender": address_from_public_key(public_key),
        "recipient": recipient,
        "amount_minor": amount_minor,
        "nonce": nonce,
        "public_key": public_key.hex(),
    }

    signature = private_key.sign(
        transaction_signing_bytes(transaction)
    )

    transaction["signature"] = signature.hex()
    return transaction

def create_signed_registration_transaction(private_key):
    """Täze hasaby hasaba almak üçin gol çekilen tranzaksiýa döretmek."""
    if not isinstance(private_key, Ed25519PrivateKey):
        raise ValueError("Invalid private key")

    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )

    transaction = {
        "type": "register_account",
        "address": address_from_public_key(public_key),
        "public_key": public_key.hex(),
    }

    signature = private_key.sign(
        transaction_signing_bytes(transaction)
    )

    transaction["signature"] = signature.hex()

    return transaction

def create_signed_mint_transaction(
    issuer_private_key,
    recipient,
    amount_minor,
    nonce,
):
    """Emissiýa üçin gol çekilen tranzaksiýa döretmek."""
    if not isinstance(issuer_private_key, Ed25519PrivateKey):
        raise ValueError("Invalid issuer private key")

    if not isinstance(recipient, str) or not recipient.strip():
        raise ValueError("Recipient must not be empty")

    if type(amount_minor) is not int or not 0 < amount_minor <= MAX_INTEGER:
        raise ValueError("TMC möçberi nädogry.")

    if type(nonce) is not int or not 0 < nonce <= MAX_INTEGER:
        raise ValueError("Emissiýa nonce bahasy nädogry.")

    public_key = issuer_private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )

    transaction = {
        "type": "mint",
        "recipient": recipient,
        "amount_minor": amount_minor,
        "nonce": nonce,
        "public_key": public_key.hex(),
    }

    signature = issuer_private_key.sign(
        transaction_signing_bytes(transaction)
    )

    transaction["signature"] = signature.hex()

    return transaction

def create_signed_governance_transaction(
    governance_private_key,
    transaction_type,
    address,
    reason,
    nonce,
):
    """Toruň hasabyny doňdurmak ýa-da doňuny aýyrmak üçin gol çekmek."""

    if not isinstance(governance_private_key, Ed25519PrivateKey):
        raise ValueError("Dolandyryş açary nädogry.")

    if transaction_type not in ("freeze_account", "unfreeze_account"):
        raise ValueError("Dolandyryş buýrugynyň görnüşi nädogry.")

    if not isinstance(address, str) or not address.strip():
        raise ValueError("Hasabyň salgysy boş bolmaly däl.")

    if len(address) > 128:
        raise ValueError("Hasabyň salgysy rugsat edilen çäkden uzyn.")

    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Sebäp görkezilmeli.")

    reason = reason.strip()

    if len(reason) > 500:
        raise ValueError("Sebäp 500 nyşandan köp bolmaly däl.")

    if type(nonce) is not int or not 0 < nonce <= MAX_INTEGER:
        raise ValueError("Dolandyryş nonce bahasy nädogry.")

    public_key = governance_private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )

    transaction = {
        "type": transaction_type,
        "address": address,
        "reason": reason,
        "nonce": nonce,
        "public_key": public_key.hex(),
    }

    signature = governance_private_key.sign(
        transaction_signing_bytes(transaction)
    )

    transaction["signature"] = signature.hex()

    return transaction


def create_signed_freeze_transaction(
    governance_private_key,
    address,
    reason,
    nonce,
):
    return create_signed_governance_transaction(
        governance_private_key,
        "freeze_account",
        address,
        reason,
        nonce,
    )


def create_signed_unfreeze_transaction(
    governance_private_key,
    address,
    reason,
    nonce,
):
    return create_signed_governance_transaction(
        governance_private_key,
        "unfreeze_account",
        address,
        reason,
        nonce,
    )


def verify_transaction(transaction):
    """Tranzaksiýanyň gurluşyny we goluny barlamak."""
    try:
        if not isinstance(transaction, dict):
            return False

        tx_type = transaction.get("type")

        if tx_type == "transfer":
            expected_fields = {
                "type",
                "sender",
                "recipient",
                "amount_minor",
                "nonce",
                "public_key",
                "signature",
            }

            if set(transaction.keys()) != expected_fields:
                return False

            if not isinstance(transaction["sender"], str):
                return False

            if not isinstance(transaction["recipient"], str):
                return False

            if not transaction["sender"].strip():
                return False

            if not transaction["recipient"].strip():
                return False

            if type(transaction["amount_minor"]) is not int:
                return False

            if not 0 < transaction["amount_minor"] <= MAX_INTEGER:
                return False

            if type(transaction["nonce"]) is not int:
                return False

            if not 0 < transaction["nonce"] <= MAX_INTEGER:
                return False

        elif tx_type == "register_account":
            expected_fields = {
                "type",
                "address",
                "public_key",
                "signature",
            }

            if set(transaction.keys()) != expected_fields:
                return False

            if not isinstance(transaction["address"], str):
                return False

            if not transaction["address"].strip():
                return False

        elif tx_type == "mint":
            expected_fields = {
                "type",
                "recipient",
                "amount_minor",
                "nonce",
                "public_key",
                "signature",
            }

            if set(transaction.keys()) != expected_fields:
                return False

            if not isinstance(transaction["recipient"], str):
                return False

            if not transaction["recipient"].strip():
                return False

            if type(transaction["amount_minor"]) is not int:
                return False

            if not 0 < transaction["amount_minor"] <= MAX_INTEGER:
                return False

            if type(transaction["nonce"]) is not int:
                return False

            if not 0 < transaction["nonce"] <= MAX_INTEGER:
                return False
        
        elif tx_type in ("freeze_account", "unfreeze_account"):
            expected_fields = {
                "type",
                "address",
                "reason",
                "nonce",
                "public_key",
                "signature",
            }

            if set(transaction.keys()) != expected_fields:
                return False

            if not isinstance(transaction["address"], str):
                return False

            if not transaction["address"].strip():
                return False

            if len(transaction["address"]) > 128:
                return False

            if not isinstance(transaction["reason"], str):
                return False

            if not transaction["reason"].strip():
                return False

            if len(transaction["reason"]) > 500:
                return False

            if type(transaction["nonce"]) is not int:
                return False

            if not 0 < transaction["nonce"] <= MAX_INTEGER:
                return False

        else:
            return False

        if not isinstance(transaction["public_key"], str):
            return False

        if not isinstance(transaction["signature"], str):
            return False

        public_key_bytes = bytes.fromhex(transaction["public_key"])
        signature_bytes = bytes.fromhex(transaction["signature"])

        if len(public_key_bytes) != 32:
            return False

        if len(signature_bytes) != 64:
            return False

        if transaction["public_key"] != public_key_bytes.hex():
            return False

        if transaction["signature"] != signature_bytes.hex():
            return False

        expected_address = address_from_public_key(public_key_bytes)

        if tx_type == "transfer":
            if transaction["sender"] != expected_address:
                return False

        elif tx_type == "register_account":
            if transaction["address"] != expected_address:
                return False

# Mint üçin emitentiň açary TMCApp tarapyndan barlanýar.

        public_key = Ed25519PublicKey.from_public_bytes(
            public_key_bytes
        )

        public_key.verify(
            signature_bytes,
            transaction_signing_bytes(transaction),
        )

        return True

    except (
        ValueError,
        TypeError,
        KeyError,
        InvalidSignature,
    ):
        return False

def transaction_id(transaction):
    """Calculate an identifier for a valid signed transaction."""
    if not verify_transaction(transaction):
        raise ValueError("Cannot identify an invalid transaction")

    signature = bytes.fromhex(transaction["signature"])
    return hashlib.sha256(
        transaction_signing_bytes(transaction) + signature
    ).hexdigest()


def apply_signed_transfer(storage, transaction):
    if not verify_transaction(transaction):
        raise ValueError("Invalid transaction signature")

    sender_account = storage.get_account(
        transaction["sender"]
    )

    if sender_account is None:
        raise ValueError("Sender account does not exist")

    if sender_account["public_key"] != transaction["public_key"]:
        raise ValueError(
            "Public key is not registered to sender"
        )

    return storage.transfer(
        sender=transaction["sender"],
        recipient=transaction["recipient"],
        amount_minor=transaction["amount_minor"],
        nonce=transaction["nonce"],
    )


def encode_transaction(transaction):
    """Convert a transaction dictionary into canonical JSON bytes."""
    if not isinstance(transaction, dict):
        raise ValueError("Transaction must be a dictionary")

    return canonical_json(transaction)


def decode_transaction(raw):
    """Decode and validate the canonical transaction representation."""
    if not isinstance(raw, bytes):
        raise ValueError("Transaction data must be bytes")

    if not raw or len(raw) > 16_384:
        raise ValueError("Invalid transaction size")

    try:
        transaction = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("Invalid transaction JSON") from None

    if not isinstance(transaction, dict):
        raise ValueError("Transaction must be a JSON object")

    # Require one canonical byte representation for each transaction.
    if encode_transaction(transaction) != raw:
        raise ValueError("Transaction JSON is not canonical")

    if not verify_transaction(transaction):
        raise ValueError("Invalid transaction signature")

    return transaction

def apply_block_transactions(storage, transactions):
    """Validate and atomically apply a block's transfers."""
    if not isinstance(transactions, list):
        raise ValueError("Transactions must be a list")

    transfers = []

    # Ähli tranzaksiýalary balansy üýtgetmezden öň barlamak.
    for transaction in transactions:
        if not isinstance(transaction, dict):
            raise ValueError("Invalid transaction format")

        if transaction.get("type") != "transfer":
            raise ValueError(
                "Only transfer transactions are supported"
            )

        if not verify_transaction(transaction):
            raise ValueError("Invalid transaction signature")

        sender_account = storage.get_account(
            transaction["sender"]
        )

        if sender_account is None:
            raise ValueError("Sender account does not exist")

        if sender_account["public_key"] != transaction["public_key"]:
            raise ValueError(
                "Public key is not registered to sender"
            )

        transfers.append({
            "sender": transaction["sender"],
            "recipient": transaction["recipient"],
            "amount_minor": transaction["amount_minor"],
            "nonce": transaction["nonce"],
        })

    return storage.transfer_batch(transfers)
