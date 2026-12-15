
from pathlib import Path
from getpass import getpass

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PrivateFormat,
    BestAvailableEncryption,
)

from tmc_transaction import generate_keypair


def main():
    # Chep açarlary taslamanyň daşynda saklaýarys.
    key_dir = Path.home() / "TMC-governance"

    private_path = key_dir / "governance_private_key.pem"
    public_path = key_dir / "governance_public_key.hex"

    key_dir.mkdir(parents=True, exist_ok=True)

    if private_path.exists() or public_path.exists():
        print("Governance key faýllary eýýäm bar.")
        print("Howpsuzlyk üçin täze açarlar döredilmedi.")
        return

    password = getpass("Governance private key üçin parol giriziň: ")

    if len(password) < 16:
        print("Ýalňyşlyk: parol azyndan 16 nyşan bolmaly.")
        return

    confirm = getpass("Paroly gaýtadan giriziň: ")

    if password != confirm:
        print("Ýalňyşlyk: parollar gabat gelenok.")
        return

    private_key, public_key = generate_keypair()

    encrypted_private_key = private_key.private_bytes(
        encoding=Encoding.PEM,
        format=PrivateFormat.PKCS8,
        encryption_algorithm=BestAvailableEncryption(
            password.encode("utf-8")
        ),
    )

    public_key_hex = public_key.hex()

    private_path.write_bytes(encrypted_private_key)
    public_path.write_text(public_key_hex, encoding="ascii")

    print("\n=== GOVERNANCE KEY PAIR CREATED ===")
    print(f"Public key: {public_key_hex}")
    print(f"Private key file: {private_path}")
    print(f"Public key file: {public_path}")
    print("\nPrivate key ekrana çykarylmady.")
    print("Paroly ýitirmäň: ol private key-i açmak üçin zerur.")


if __name__ == "__main__":
    main()
