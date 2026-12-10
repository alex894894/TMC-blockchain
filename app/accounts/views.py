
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
from django.contrib.auth.views import LoginView
from django.urls import reverse

MAX_KEYSTORE_SIZE = 32 * 1024
MAX_TRANSACTION_SIZE = 8 * 1024


def register_view(request):
    if request.user.is_authenticated:
        return redirect("dashboard")

    if request.method == "POST":
        form = RegistrationForm(request.POST)

        if form.is_valid():
            try:
                with transaction.atomic():
                    user = form.save()

            except IntegrityError as e:
                print("REGISTRATION INTEGRITY ERROR:", repr(e))

                form.add_error(
                    None,
                    "Ulanyjy maglumatlaryny maglumatlar "
                    "bazasynda saklamak başartmady.",
                )
                
            else:
                login(request, user)

                messages.success(
                    request,
                    "Hasabyňyz üstünlikli döredildi. "
                    "Indi TMC gapjygyny aýratyn döredip bilersiňiz.",
                )

                return redirect("dashboard")

    else:
        form = RegistrationForm()

    return render(
        request,
        "accounts/register.html",
        {"form": form},
    )


@login_required
def dashboard_view(request):
    has_wallet = Wallet.objects.filter(
        user=request.user
    ).exists()

    return render(
        request,
        "accounts/dashboard.html",
        {
            "has_wallet": has_wallet,
        },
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
        # 1. Maglumatlary almak we barlamak.
        try:
            transaction_raw = request.POST.get(
                "wallet_transaction", ""
            )
            keystore_raw = request.POST.get(
                "wallet_keystore", ""
            )

            if len(transaction_raw.encode("utf-8")) > MAX_TRANSACTION_SIZE:
                raise ValueError("Tranzaksiýanyň ölçegi rugsat edilenden uly.")

            if len(keystore_raw.encode("utf-8")) > MAX_KEYSTORE_SIZE:
                raise ValueError("Keystore ölçegi rugsat edilenden uly.")

            transaction_data = json.loads(transaction_raw)
            keystore = json.loads(keystore_raw)

            wallet_address = request.POST.get(
                "wallet_address", ""
            )
            wallet_public_key = request.POST.get(
                "wallet_public_key", ""
            )

            if not isinstance(transaction_data, dict):
                raise ValueError("Tranzaksiýa maglumatlary nädogry.")

            if transaction_data.get("type") != "register_account":
                raise ValueError("Tranzaksiýanyň görnüşi nädogry.")

            if not re.fullmatch(
                r"[0-9a-f]{64}",
                wallet_public_key,
            ):
                raise ValueError("Public Key formaty nädogry.")

            if not verify_transaction(transaction_data):
                raise ValueError("Tranzaksiýanyň goly nädogry.")

            expected_address = address_from_public_key(
                bytes.fromhex(wallet_public_key)
            )

            if transaction_data.get("address") != expected_address:
                raise ValueError("Tranzaksiýa salgysy gabat gelenok.")

            if transaction_data.get("public_key") != wallet_public_key:
                raise ValueError("Public Key gabat gelenok.")

            if wallet_address != expected_address:
                raise ValueError("Wallet Address nädogry.")

            # Keystore-yň Address we Public Key bilen gabat gelmegini barlamak.
            candidate_wallet = Wallet(
                user=request.user,
                address=expected_address,
                public_key=wallet_public_key,
            )

            if not _validate_keystore(keystore, candidate_wallet):
                raise ValueError("Keystore maglumatlary nädogry.")

        except (
            ValueError,
            TypeError,
            json.JSONDecodeError,
        ):
            messages.error(
                request,
                "Gapjyk maglumatlaryny, Keystore ýa-da "
                "tranzaksiýanyň goluny barlap bolmady.",
            )
            return redirect("wallet")

        # 2. Bar bolan gapjygyň ýagdaýyny barlamak.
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

        # 3. Wallet we Encrypted Keystore maglumatlaryny saklamak.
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
                        raise ValueError(
                            "Bu ulanyja eýýäm başga gapjyk birikdirilen."
                        )

                    if (
                        wallet.public_key
                        and wallet.public_key != wallet_public_key
                    ):
                        raise ValueError(
                            "Gapjygyň Public Key açary gabat gelenok."
                        )

                    if (
                        wallet.encrypted_keystore is not None
                        and wallet.encrypted_keystore != keystore
                    ):
                        raise ValueError(
                            "Öň saklanan Keystore-y çalşyrmak bolmaz."
                        )

                    wallet.address = expected_address
                    wallet.public_key = wallet_public_key

                    if wallet.encrypted_keystore is None:
                        wallet.encrypted_keystore = keystore
                        wallet.keystore_version = 2

                    wallet.save(update_fields=[
                        "address",
                        "public_key",
                        "encrypted_keystore",
                        "keystore_version",
                        "keystore_updated_at",
                    ])

                else:
                    wallet = Wallet.objects.create(
                        user=request.user,
                        address=expected_address,
                        public_key=wallet_public_key,
                        encrypted_keystore=keystore,
                        keystore_version=2,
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

        except ValueError as error:
            messages.error(request, str(error))
            return redirect("wallet")

        # 4. Tranzaksiýany Blockchain toruna ibermek.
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

            wallet.save(update_fields=[
                "registration_status",
            ])

            messages.warning(
                request,
                "TMC toruna birikmek başartmady. "
                "Keystore saklandy. Soňra gaýtadan synanyşyň.",
            )

        return redirect("wallet")

    # 5. Wallet sahypasyny görkezmek.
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



class CustomLoginView(LoginView):
    def get_default_redirect_url(self):
        if self.request.user.is_staff:
            return reverse("administration:dashboard")

        return reverse("dashboard")