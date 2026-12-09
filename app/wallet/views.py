
import base64
import json
import re

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404
from django.views.decorators.http import require_http_methods
from .blockchain_service import submit_signed_transfer


from .models import Wallet
from .blockchain_service import (
    get_wallet_account,
    get_network_status,
    sync_wallet_registration,
)
from tmc_rpc_client import TMCClientError


MAX_KEYSTORE_SIZE = 32 * 1024
PBKDF2_ITERATIONS = 600_000


def _valid_base64(value, min_length, max_length):
    if not isinstance(value, str):
        return False

    try:
        decoded = base64.b64decode(value, validate=True)
    except (ValueError, TypeError):
        return False

    return min_length <= len(decoded) <= max_length


def _validate_keystore(keystore, wallet):
    if not isinstance(keystore, dict):
        return False

    required_fields = {
        "format",
        "version",
        "address",
        "public_key",
        "encrypted_private_key",
        "dek_wrappers",
    }

    if set(keystore.keys()) != required_fields:
        return False

    if keystore.get("format") != "TMC-WALLET-VAULT":
        return False

    if keystore.get("version") != 2:
        return False

    if keystore.get("address") != wallet.address:
        return False

    public_key = keystore.get("public_key")

    if not isinstance(public_key, str):
        return False

    if not re.fullmatch(r"[0-9a-fA-F]{64}", public_key):
        return False

    if public_key.lower() != wallet.public_key.lower():
        return False

    encrypted_private_key = keystore.get("encrypted_private_key")

    if not isinstance(encrypted_private_key, dict):
        return False

    if set(encrypted_private_key.keys()) != {
        "algorithm",
        "iv",
        "ciphertext",
    }:
        return False

    if encrypted_private_key.get("algorithm") != "AES-256-GCM":
        return False

    if not _valid_base64(
        encrypted_private_key.get("iv"),
        12,
        12,
    ):
        return False

    if not _valid_base64(
        encrypted_private_key.get("ciphertext"),
        16,
        4096,
    ):
        return False

    wrappers = keystore.get("dek_wrappers")

    if not isinstance(wrappers, dict):
        return False

    if set(wrappers.keys()) != {"password", "recovery"}:
        return False

    password_wrapper = wrappers["password"]
    recovery_wrapper = wrappers["recovery"]

    if not isinstance(password_wrapper, dict):
        return False

    if not isinstance(recovery_wrapper, dict):
        return False

    password_fields = {
        "algorithm",
        "kdf",
        "iterations",
        "salt",
        "iv",
        "ciphertext",
    }

    recovery_fields = {
        "algorithm",
        "kdf",
        "salt",
        "iv",
        "ciphertext",
    }

    if set(password_wrapper.keys()) != password_fields:
        return False

    if set(recovery_wrapper.keys()) != recovery_fields:
        return False

    if password_wrapper.get("algorithm") != "AES-256-GCM":
        return False

    if password_wrapper.get("kdf") != "PBKDF2-SHA256":
        return False

    if password_wrapper.get("iterations") != PBKDF2_ITERATIONS:
        return False

    if recovery_wrapper.get("algorithm") != "AES-256-GCM":
        return False

    if recovery_wrapper.get("kdf") != "HKDF-SHA256":
        return False

    for wrapper in (password_wrapper, recovery_wrapper):
        if not _valid_base64(wrapper.get("salt"), 16, 16):
            return False

        if not _valid_base64(wrapper.get("iv"), 12, 12):
            return False

        # 32-byte DEK + 16-byte AES-GCM authentication tag.
        if not _valid_base64(wrapper.get("ciphertext"), 48, 48):
            return False

    return True


@login_required
def wallet_dashboard(request):
    wallet = get_object_or_404(Wallet, user=request.user)

    balance = None
    nonce = None
    network = None
    blockchain_error = None

    try:
        account = sync_wallet_registration(wallet)
        network = get_network_status()

        if account is not None:
            balance = account["balance_minor"] / 100
            nonce = account["nonce"]

    except TMCClientError:
        blockchain_error = "TMC blokcheýn ulgamy bilen baglanyşyk ýok."

    return render(request, "wallet/dashboard.html", {
        "wallet": wallet,
        "balance": balance,
        "nonce": nonce,
        "network": network,
        "blockchain_error": blockchain_error,
    })


@login_required
@require_http_methods(["GET", "POST"])
def wallet_keystore(request):
    wallet = get_object_or_404(Wallet, user=request.user)

    if request.method == "GET":
        if wallet.encrypted_keystore is None:
            return JsonResponse(
                {"error": "Şifrlenen gapjyk bukjasy tapylmady."},
                status=404,
            )

        return JsonResponse({
            "keystore": wallet.encrypted_keystore,
            "version": wallet.keystore_version,
            "updated_at": (
                wallet.keystore_updated_at.isoformat()
                if wallet.keystore_updated_at
                else None
            ),
        })

    if len(request.body) > MAX_KEYSTORE_SIZE:
        return JsonResponse(
            {"error": "Gapjyk bukjasy rugsat edilen ölçegden uly."},
            status=413,
        )

    if request.content_type != "application/json":
        return JsonResponse(
            {"error": "JSON formatyndaky maglumat talap edilýär."},
            status=415,
        )

    try:
        data = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse(
            {"error": "JSON maglumatlary nädogry."},
            status=400,
        )

    if not isinstance(data, dict) or set(data.keys()) != {"keystore"}:
        return JsonResponse(
            {"error": "Talap maglumatlarynyň gurluşy nädogry."},
            status=400,
        )

    keystore = data["keystore"]

    if wallet.encrypted_keystore is not None:
        return JsonResponse(
            {
                "error": (
                    "Gapjyk bukjasy öň saklanypdyr. "
                    "Ony çalyşmak üçin aýratyn howpsuz täzelenme "
                    "mehanizmi gerek."
                )
            },
            status=409,
        )

    if not _validate_keystore(keystore, wallet):
        return JsonResponse(
            {"error": "Şifrlenen gapjyk bukjasynyň gurluşy nädogry."},
            status=400,
        )

    wallet.encrypted_keystore = keystore
    wallet.keystore_version = 2
    wallet.save(update_fields=[
        "encrypted_keystore",
        "keystore_version",
        "keystore_updated_at",
    ])

    return JsonResponse({
        "message": "Şifrlenen gapjyk bukjasy üstünlikli saklandy.",
        "version": wallet.keystore_version,
    }, status=201)


@login_required
@require_http_methods(["POST"])
def wallet_transfer(request):
    wallet = get_object_or_404(Wallet, user=request.user)

    if wallet.registration_status != Wallet.RegistrationStatus.REGISTERED:
        return JsonResponse(
            {"error": "Gapjyk blokçeýnde hasaba alynmadyk."},
            status=400,
        )

    if not wallet.address or not wallet.public_key:
        return JsonResponse(
            {"error": "Gapjyk maglumatlary doly däl."},
            status=400,
        )

    if len(request.body) > 16 * 1024:
        return JsonResponse(
            {"error": "Tranzaksiýanyň ölçegi rugsat edilenden uly."},
            status=413,
        )

    if request.content_type != "application/json":
        return JsonResponse(
            {"error": "JSON formatyndaky maglumat talap edilýär."},
            status=415,
        )

    try:
        data = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse(
            {"error": "JSON maglumatlary nädogry."},
            status=400,
        )

    if not isinstance(data, dict) or set(data.keys()) != {"transaction"}:
        return JsonResponse(
            {"error": "Talap maglumatlarynyň gurluşy nädogry."},
            status=400,
        )

    try:
        result = submit_signed_transfer(
            wallet,
            data["transaction"],
        )
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=400)
    except TMCClientError:
        return JsonResponse(
            {"error": "TMC blokçeýn ulgamy bilen baglanyşyk ýok."},
            status=503,
        )

    return JsonResponse({
        "message": "Tranzaksiýa tora iberildi.",
        "tx_hash": result["hash"],
        "code": result["code"],
    }, status=200)
