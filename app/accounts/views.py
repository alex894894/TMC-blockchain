
import base64
import json
import re
from decimal import Decimal
from io import BytesIO

import qrcode
from qrcode.image.svg import SvgPathImage

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import render, redirect

from tmc_constants import TMC_UNIT
from tmc_transaction import (
    verify_transaction,
    address_from_public_key,
)
from tmc_rpc_client import TMCClientError

from .forms import RegistrationForm
from wallet.models import Wallet
from wallet.blockchain_service import (
    register_signed_wallet_on_blockchain,
    sync_wallet_registration,
)
from wallet.views import _validate_keystore


MAX_KEYSTORE_SIZE = 32 * 1024
MAX_TRANSACTION_SIZE = 8 * 1024


def register_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")

    if request.method == "POST":
        form = RegistrationForm(request.POST)

        if form.is_valid():
            transaction_raw = request.POST.get(
                "wallet_transaction", ""
            )
            keystore_raw = request.POST.get(
                "wallet_keystore", ""
            )
            wallet_address = request.POST.get(
                "wallet_address", ""
            )
            wallet_public_key = request.POST.get(
                "wallet_public_key", ""
            )

            try:
                if not transaction_raw or not keystore_raw:
                    raise ValueError(
                        "Gapjyk maglumatlary tapylmady."
                    )

                if len(transaction_raw.encode("utf-8")) > MAX_TRANSACTION_SIZE:
                    raise ValueError(
                        "Tranzaksiýanyň ölçegi rugsat edilenden uly."
                    )

                if len(keystore_raw.encode("utf-8")) > MAX_KEYSTORE_SIZE:
                    raise ValueError(
                        "Gapjyk bukjasynyň ölçegi rugsat edilenden uly."
                    )

                transaction_data = json.loads(transaction_raw)
                keystore = json.loads(keystore_raw)

                if not isinstance(transaction_data, dict):
                    raise ValueError(
                        "Tranzaksiýanyň gurluşy nädogry."
                    )

                if transaction_data.get("type") != "register_account":
                    raise ValueError(
                        "Tranzaksiýanyň görnüşi nädogry."
                    )

                if not re.fullmatch(
                    r"[0-9a-f]{64}",
                    wallet_public_key,
                ):
                    raise ValueError(
                        "Açyk açaryň formaty nädogry."
                    )

                if not verify_transaction(transaction_data):
                    raise ValueError(
                        "Tranzaksiýanyň goly nädogry."
                    )

                expected_address = address_from_public_key(
                    bytes.fromhex(wallet_public_key)
                )

                if (
                    transaction_data.get("address")
                    != expected_address
                ):
                    raise ValueError(
                        "Tranzaksiýanyň salgysy gabat gelenok."
                    )

                if (
                    transaction_data.get("public_key")
                    != wallet_public_key
                ):
                    raise ValueError(
                        "Tranzaksiýanyň açyk açary gabat gelenok."
                    )

                if wallet_address != expected_address:
                    raise ValueError(
                        "Gapjyk salgysy nädogry."
                    )

                if (
                    not isinstance(keystore, dict)
                    or keystore.get("address") != expected_address
                    or keystore.get("public_key") != wallet_public_key
                ):
                    raise ValueError(
                        "Keystore maglumatlary gapjyk bilen gabat gelenok."
                    )

                # Validate the V2 keystore before saving anything.
                temporary_wallet = Wallet(
                    address=expected_address,
                    public_key=wallet_public_key,
                )

                if not _validate_keystore(
                    keystore,
                    temporary_wallet,
                ):
                    raise ValueError(
                        "Şifrlenen gapjyk bukjasynyň gurluşy nädogry."
                    )

            except (
                ValueError,
                TypeError,
                KeyError,
                json.JSONDecodeError,
            ):
                form.add_error(
                    None,
                    "Gapjyk maglumatlaryny, keystore ýa-da "
                    "tranzaksiýanyň goluny barlap bolmady.",
                )

                return render(
                    request,
                    "accounts/register.html",
                    {"form": form},
                )

            try:
                # Create the Django user and wallet in one DB transaction.
                with transaction.atomic():
                    user = form.save(commit=False)
                    user.save()

                    wallet = Wallet.objects.create(
                        user=user,
                        address=expected_address,
                        public_key=wallet_public_key,
                        encrypted_keystore=keystore,
                        keystore_version=2,
                        registration_status=(
                            Wallet.RegistrationStatus.PENDING
                        ),
                    )

            except IntegrityError:
                form.add_error(
                    None,
                    "Ulanyjy ýa-da gapjyk maglumatlaryny "
                    "maglumatlar bazasynda saklamak başartmady.",
                )

                return render(
                    request,
                    "accounts/register.html",
                    {"form": form},
                )

            # The DB records are saved. Now submit the signed transaction.
            try:
                result = register_signed_wallet_on_blockchain(
                    transaction_data
                )

                wallet.registration_tx_hash = result.get("hash")

                if result.get("code") == 0:
                    wallet.registration_status = (
                        Wallet.RegistrationStatus.SUBMITTED
                    )
                else:
                    wallet.registration_status = (
                        Wallet.RegistrationStatus.FAILED
                    )

                wallet.save(update_fields=[
                    "registration_status",
                    "registration_tx_hash",
                ])

            except TMCClientError:
                # Keep the wallet and keystore; blockchain submission can retry.
                wallet.registration_status = (
                    Wallet.RegistrationStatus.PENDING
                )
                wallet.save(update_fields=["registration_status"])

            login(request, user)

            if (
                wallet.registration_status
                == Wallet.RegistrationStatus.SUBMITTED
            ):
                messages.success(
                    request,
                    "Hasabyňyz we TMC gapjygyňyz döredildi. "
                    "Hasaba alyş tranzaksiýasy tora iberildi.",
                )
            elif (
                wallet.registration_status
                == Wallet.RegistrationStatus.FAILED
            ):
                messages.warning(
                    request,
                    "Hasap we gapjyk döredildi, ýöne blokçeýn "
                    "tranzaksiýasy kabul edilmedi.",
                )
            else:
                messages.warning(
                    request,
                    "Hasap we gapjyk döredildi. TMC toruna "
                    "birikmek başartmady; hasaba alyş soňra "
                    "gaýtadan synanyşylar.",
                )

            return redirect("wallet")

    else:
        form = RegistrationForm()

    return render(
        request,
        "accounts/register.html",
        {"form": form},
    )


@login_required
def dashboard_view(request):
    return render(
        request,
        "accounts/dashboard.html",
    )


def generate_wallet_qr(address):
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=6,
        border=4,
    )

    qr.add_data(address)
    qr.make(fit=True)

    image = qr.make_image(image_factory=SvgPathImage)

    buffer = BytesIO()
    image.save(buffer)

    encoded_image = base64.b64encode(
        buffer.getvalue()
    ).decode("ascii")

    return f"data:image/svg+xml;base64,{encoded_image}"


@login_required
def wallet_view(request):
    if request.method == "POST":
        try:
            transaction_data = json.loads(
                request.POST.get("wallet_transaction", "")
            )

            wallet_address = request.POST.get(
                "wallet_address", ""
            )
            wallet_public_key = request.POST.get(
                "wallet_public_key", ""
            )

            if not isinstance(transaction_data, dict):
                raise ValueError(
                    "Nädogry tranzaksiýa maglumatlary."
                )

            if transaction_data.get("type") != "register_account":
                raise ValueError(
                    "Tranzaksiýanyň görnüşi nädogry."
                )

            if not re.fullmatch(
                r"[0-9a-f]{64}",
                wallet_public_key,
            ):
                raise ValueError(
                    "Açyk açaryň formaty nädogry."
                )

            if not verify_transaction(transaction_data):
                raise ValueError(
                    "Tranzaksiýanyň goly nädogry."
                )

            expected_address = address_from_public_key(
                bytes.fromhex(wallet_public_key)
            )

            if transaction_data.get("address") != expected_address:
                raise ValueError(
                    "Tranzaksiýa salgysy gabat gelenok."
                )

            if transaction_data.get("public_key") != wallet_public_key:
                raise ValueError(
                    "Açyk açar gabat gelenok."
                )

            if wallet_address != expected_address:
                raise ValueError(
                    "Gapjyk salgysy nädogry."
                )

        except (
            ValueError,
            TypeError,
            json.JSONDecodeError,
        ):
            messages.error(
                request,
                "Gapjyk maglumatlaryny ýa-da goluny "
                "barlap bolmady.",
            )
            return redirect("wallet")

        
        # Bar bolan gapjygyň hasaba alyş ýagdaýyny barlamak.
        existing_wallet = Wallet.objects.filter(
            user=request.user
        ).first()

        if existing_wallet:
            try:
                sync_wallet_registration(existing_wallet)

            except TMCClientError:
                if existing_wallet.registration_tx_hash:
                    messages.warning(
                        request,
                        "Öňki tranzaksiýanyň ýagdaýyny barlamak "
                        "başartmady. Täze tranzaksiýa iberilmedi.",
                    )
                    return redirect("wallet")

            if (
                existing_wallet.registration_status
                == Wallet.RegistrationStatus.REGISTERED
            ):
                messages.info(
                    request,
                    "Bu gapjyk eýýäm TMC torunda hasaba alnan.",
                )
                return redirect("wallet")

            if (
                existing_wallet.registration_tx_hash
                and existing_wallet.registration_status
                in (
                    Wallet.RegistrationStatus.PENDING,
                    Wallet.RegistrationStatus.SUBMITTED,
                )
            ):
                messages.warning(
                    request,
                    "Öňki hasaba alyş tranzaksiýasy heniz "
                    "tassyklanmady. Täze tranzaksiýa iberilmedi.",
                )
                return redirect("wallet")

        try:
            with transaction.atomic():
                wallet = Wallet.objects.select_for_update().filter(
                    user=request.user
                ).first()

                if wallet is not None:
                    if (
                        wallet.address
                        and wallet.address != expected_address
                    ):
                        messages.error(
                            request,
                            "Bu ulanyja eýýäm başga gapjyk birikdirilen.",
                        )
                        return redirect("wallet")

                    if (
                        wallet.public_key
                        and wallet.public_key != wallet_public_key
                    ):
                        messages.error(
                            request,
                            "Gapjygyň açyk açary gabat gelenok.",
                        )
                        return redirect("wallet")

                    if (
                        wallet.registration_status
                        == Wallet.RegistrationStatus.REGISTERED
                    ):
                        messages.info(
                            request,
                            "Bu gapjyk eýýäm TMC torunda hasaba alnan.",
                        )
                        return redirect("wallet")

                    wallet.address = expected_address
                    wallet.public_key = wallet_public_key
                    wallet.save(
                        update_fields=[
                            "address",
                            "public_key",
                        ]
                    )

                else:
                    wallet = Wallet.objects.create(
                        user=request.user,
                        address=expected_address,
                        public_key=wallet_public_key,
                        registration_status=(
                            Wallet.RegistrationStatus.PENDING
                        ),
                    )

        except IntegrityError:
            messages.error(
                request,
                "Bu gapjyk salgysy başga ulanyja degişli.",
            )
            return redirect("wallet")

        try:
            result = register_signed_wallet_on_blockchain(
                transaction_data
            )

            wallet.registration_tx_hash = result.get("hash")

            if result.get("code") == 0:
                wallet.registration_status = (
                    Wallet.RegistrationStatus.SUBMITTED
                )
                messages.success(
                    request,
                    "Hasaba alyş tranzaksiýasy TMC toruna iberildi.",
                )
            else:
                wallet.registration_status = (
                    Wallet.RegistrationStatus.FAILED
                )
                messages.error(
                    request,
                    "Tranzaksiýa TMC tory tarapyndan kabul edilmedi.",
                )

            wallet.save(update_fields=[
                "registration_status",
                "registration_tx_hash",
            ])

        except TMCClientError:
            wallet.registration_status = (
                Wallet.RegistrationStatus.PENDING
            )
            wallet.save(update_fields=["registration_status"])

            messages.warning(
                request,
                "TMC toruna birikmek başartmady. "
                "Soňra gaýtadan synanyşyň.",
            )

        return redirect("wallet")

    wallet = Wallet.objects.filter(
        user=request.user
    ).first()

    wallet_balance_minor = None
    wallet_nonce = None
    wallet_qr_code = None
    network_error = None

    if wallet and wallet.address:
        wallet_qr_code = generate_wallet_qr(
            wallet.address
        )

        try:
            account = sync_wallet_registration(wallet)

            if account is not None:
                wallet_balance_minor = account.get(
                    "balance_minor"
                )
                wallet_nonce = account.get("nonce")

        except TMCClientError:
            network_error = (
                "TMC toruna birikmek başartmady. "
                "Balansy täzeden ýüklemek üçin soňra synanyşyň."
            )

    wallet_balance_display = None

    if wallet_balance_minor is not None:
        wallet_balance_display = (
            Decimal(wallet_balance_minor)
            / Decimal(TMC_UNIT)
        ).quantize(Decimal("0.00"))

    return render(
        request,
        "accounts/wallet.html",
        {
            "wallet": wallet,
            "wallet_balance_minor": wallet_balance_minor,
            "wallet_nonce": wallet_nonce,
            "wallet_qr_code": wallet_qr_code,
            "network_error": network_error,
            "wallet_balance_display": wallet_balance_display,
        },
    )
