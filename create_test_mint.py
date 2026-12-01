import base64
from pathlib import Path
from getpass import getpass

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from tmc_transaction import (
    create_signed_mint_transaction,
    encode_transaction,
    transaction_id,
)

# Emitentiň açaryny ýüklemek
KEY_PATH = Path(r"C:\Users\222206\TMC-issuer\issuer_private.pem")
PUBLIC_KEY_PATH = Path(r"C:\Users\222206\TMC-issuer\issuer_public_key.txt")

# Synag üçin öň hasaba alnan alyjy
RECIPIENT = "tmc_23ddfdfe21c8dc1495e376cf3401f505d2fedaa8"

# 1 TMC = 100 minimal birlik
AMOUNT_MINOR = 100

# Häzirki issuer_nonce = 0
NONCE = 1


def main():
    if not KEY_PATH.exists():
        raise FileNotFoundError("Emitentiň açary tapylmady.")

    password = getpass("Emitentiň açar parolyny giriziň: ")

    private_key = serialization.load_pem_private_key(
        KEY_PATH.read_bytes(),
        password=password.encode("utf-8"),
    )

    if not isinstance(private_key, Ed25519PrivateKey):
        raise ValueError("Emitentiň açary Ed25519 däl.")

    public_key = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )

    # Açyk açaryň faýldaky maglumat bilen gabat gelmegini barlamak
    if PUBLIC_KEY_PATH.exists():
        expected_public_key = PUBLIC_KEY_PATH.read_text(
            encoding="utf-8"
        ).strip().lower()

        if public_key.hex() != expected_public_key:
            raise ValueError("Emitentiň açyk açary gabat gelmeýär.")

    tx = create_signed_mint_transaction(
        issuer_private_key=private_key,
        recipient=RECIPIENT,
        amount_minor=AMOUNT_MINOR,
        nonce=NONCE,
    )

    raw_tx = encode_transaction(tx)

    print("\nMint tranzaksiýasy döredildi.")
    print("Alyjy:", RECIPIENT)
    print("Möçber: 1 TMC")
    print("Nonce:", NONCE)
    print("Transaction ID:", transaction_id(tx))
    print("Public key:", public_key.hex())

    print("\nCometBFT üçin Base64 tranzaksiýa:")
    print(base64.b64encode(raw_tx).decode("ascii"))


if __name__ == "__main__":
    main()
