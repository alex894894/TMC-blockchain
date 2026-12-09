
from django.urls import path
from . import views

urlpatterns = [
    # Gapjyk dolandyryş sahypasy.
    path(
        "",
        views.wallet_dashboard,
        name="wallet_dashboard"
    ),

    # Şifrlenen gapjyk maglumatlaryny almak.
    path(
        "api/keystore/",
        views.wallet_keystore,
        name="wallet_keystore"
    ),
    path("api/transfer/", views.wallet_transfer, name="wallet_transfer"),
]
