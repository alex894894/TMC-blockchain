
from django.urls import path
from rest_framework.authtoken.views import obtain_auth_token
from . import api_views, views


urlpatterns = [
    path(
        "auth/token/",
        obtain_auth_token,
        name="api_auth_token",
    ),
    # Wallet account
    path(
        "wallet/account/",
        api_views.wallet_account_api,
        name="api_wallet_account",
    ),

    # Network status
    path(
        "network/status/",
        api_views.network_status_api,
        name="api_network_status",
    ),

    # Wallet transfer
    path(
        "wallet/transfer/",
        views.wallet_transfer,
        name="api_wallet_transfer",
    ),

    # Wallet keystore
    path(
        "wallet/keystore/",
        views.wallet_keystore,
        name="api_wallet_keystore",
    ),
]
