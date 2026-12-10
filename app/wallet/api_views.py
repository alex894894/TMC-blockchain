
from django.shortcuts import get_object_or_404

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Wallet
from .blockchain_service import (
    get_wallet_account,
    get_network_status,
)
from tmc_rpc_client import TMCClientError


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def wallet_account_api(request):
    wallet = get_object_or_404(
        Wallet,
        user=request.user,
    )

    if not wallet.address:
        return Response(
            {"error": "Wallet address is unavailable."},
            status=404,
        )

    try:
        account = get_wallet_account(wallet.address)

    except TMCClientError:
        return Response(
            {"error": "TMC network is unavailable."},
            status=503,
        )

    if account is None:
        return Response(
            {"error": "Blockchain account not found."},
            status=404,
        )

    return Response({
        "address": wallet.address,
        "public_key": wallet.public_key,
        "balance_minor": account["balance_minor"],
        "decimals": 2,
        "nonce": account["nonce"],
        "registration_status": wallet.registration_status,
    })


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def network_status_api(request):
    try:
        status_data = get_network_status()

    except TMCClientError:
        return Response(
            {"error": "TMC network is unavailable."},
            status=503,
        )

    return Response({
        "network": "TMC",
        "status": status_data,
    })
