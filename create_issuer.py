import os
from pathlib import Path
from getpass import getpass

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
)

# Emitentiň açarlaryny taslamanyň daşynda saklamak
issuer_dir = Path.home() / "TMC-issuer"
private_path = issuer_dir / "issuer_private.pem"
public_path = issuer_dir / "issuer_public_key.txt"

if private_path.exists() or public_path.exists():
    raise SystemExit(
        "Issuer açarlary eýýäm bar. Täzeden döretmek gadagan."
    )

password = getpass("Issuer üçin güýçli parol giriziň: ")
password_confirm = getpass("Paroly gaýtadan giriziň: ")

if len(password) < 16:
    raise SystemExit("Parol azyndan 16 simwol bolmaly.")

if password != password_confirm:
    raise SystemExit("Parollar gabat gelmeýär.")

issuer_dir.mkdir(parents=True, exist_ok=True)

# Täze Ed25519 açar jübütini döretmek
private_key = Ed25519PrivateKey.generate()

public_key = private_key.public_key().public_bytes(
    encoding=serialization.Encoding.Raw,
    format=serialization.PublicFormat.Raw,
)

encrypted_private_key = private_key.private_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PrivateFormat.PKCS8,
    encryption_algorithm=serialization.BestAvailableEncryption(
        password.encode("utf-8")
    ),
)

# Şifrlenen hususy açary ýazmak
with open(private_path, "xb") as file:
    file.write(encrypted_private_key)

# Diňe açyk açary ýazmak
with open(public_path, "x", encoding="ascii") as file:
    file.write(public_key.hex() + "\n")

print("\nIssuer üstünlikli döredildi.")
print("Açyk açaryň uzynlygy:", len(public_key), "baýt")
print("Açyk açar:", public_key.hex())
print("Faýllaryň ýerleşýän ýeri:", issuer_dir)
print("Hususy açar parol bilen şifrlenen.")
