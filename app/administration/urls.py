from django.urls import path
from . import views

app_name = "administration"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),

    path("validators/", views.validators, name="validators"),

    path("blocks/", views.blocks, name="blocks"),
    path(
        "blocks/<int:height>/",
        views.block_detail,
        name="block_detail",
    ),

    path("transactions/", views.transactions, name="transactions"),

    path("accounts/", views.accounts, name="accounts"),

    path("network/", views.network, name="network"),

    path("token/", views.token_management, name="token"),

    path("logs/", views.system_logs, name="logs"),

    path("settings/", views.settings, name="settings"),
]