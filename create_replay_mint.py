
import base64
import getpass
from pathlib import Path

from cryptography.hazmat.primitives import serialization

from tmc_transaction import (
    create_signed_mint_transaction,
    encode_transaction,
    transaction_id,
)

# Emitentiň açary
PRIVATE_KEY_PATH = Path(r"C:\Users\222206\TMC-issuer\issuer_private.pem")
PUBLIC_KEY_PATH = Path(r"C:\Users\222206\TMC-issuer\issuer_public_key.txt")

# Öň ulanylan nonce bilen başga tranzaksiýa
RECIPIENT = "tmc_23ddfdfe21c8dc1495e376cf3401f505d2fedaa8"
AMOUNT_MINOR = 200
NONCE = 1


def main():
    password = getpass.getpass("Issuer private key parolyny giriziň: ")

    private_key = serialization.load_pem_private_key(
        PRIVATE_KEY_PATH.read_bytes(),
        password=password.encode("utf-8"),
    )

    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )

    expected_public_key = PUBLIC_KEY_PATH.read_text(
        encoding="utf-8"
    ).strip()

    if public_key.hex() != expected_public_key:
        raise ValueError("Issuer public key gabat gelmeýär!")

    tx = create_signed_mint_transaction(
        issuer_private_key=private_key,
        recipient=RECIPIENT,
        amount_minor=AMOUNT_MINOR,
        nonce=NONCE,
    )

    tx_bytes = encode_transaction(tx)

    print("\nReplay test tranzaksiýasy döredildi.")
    print("Nonce:", NONCE)
    print("Möçber: 2 TMC")
    print("Transaction ID:", transaction_id(tx))
    print("\nBase64:")
    print(base64.b64encode(tx_bytes).decode("ascii"))


if __name__ == "__main__":
    main()
