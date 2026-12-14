from django.contrib.auth.decorators import login_required, user_passes_test
from django.shortcuts import render
from .services import (
    get_validators_status,
    get_recent_blocks,
    get_blocks_page,
    get_block_details,
    get_transactions_page,
    get_accounts_data,
    get_token_data,
    get_system_logs,
)
from django.conf import settings as django_settings
import django
from tmc_rpc_client import TMCRPCClient, TMCClientError


def admin_required(view):
    return login_required(
        user_passes_test(
            lambda user: user.is_staff,
            login_url="/accounts/login/"
        )(view),
        login_url="/accounts/login/"
    )

@admin_required
def dashboard(request):
    validator_list = get_validators_status()

    online_count = sum(
        1 for validator in validator_list
        if validator["online"]
    )

    offline_count = len(validator_list) - online_count

    heights = [
        int(v["height"])
        for v in validator_list
        if v["online"] and v["height"] is not None
    ]

    network_height = min(heights) if heights else None

    return render(request, "administration/dashboard.html", {
        "validators": validator_list,
        "online_count": online_count,
        "offline_count": offline_count,
        "total_validators": len(validator_list),
        "network_height": network_height,
    })

@admin_required
def validators(request):
    validator_list = get_validators_status()

    online_count = sum(
        1 for validator in validator_list
        if validator["online"]
    )

    return render(request, "administration/validators.html", {
        "validators": validator_list,
        "online_count": online_count,
        "total_count": len(validator_list),
        "offline_count": len(validator_list) - online_count,
    })

@admin_required
def blocks(request):
    try:
        page = int(request.GET.get("page", 1))

        if page < 1:
            page = 1

        data = get_blocks_page(page=page, page_size=20)
        error = None

    except (ValueError, TMCClientError) as exc:
        data = {
            "blocks": [],
            "page": 1,
            "total_pages": 1,
            "total_blocks": 0,
        }
        error = str(exc)

    return render(request, "administration/blocks.html", {
        **data,
        "error": error,
    })

@admin_required
def block_detail(request, height):
    try:
        block = get_block_details(height)
        error = None

        print("BLOCK DETAIL HEIGHT:", block["height"])
        print("BLOCK DETAIL TX COUNT:", len(block["transactions"]))
        print("BLOCK DETAIL TRANSACTIONS:", block["transactions"])

    except (ValueError, TMCClientError) as exc:
        block = None
        error = str(exc)
        print("BLOCK DETAIL ERROR:", error)

    return render(request, "administration/block_detail.html", {
        "block_data": block,
        "error": error,
    })

@admin_required
def transactions(request):
    search_query = request.GET.get("q", "").strip()
    tx_type = request.GET.get("type", "").strip()

    try:
        page = max(1, int(request.GET.get("page", 1)))

        data = get_transactions_page(
            page=1,
            page_size=100000,
        )

        transactions_list = data["transactions"]

        if search_query:
            query = search_query.lower()
            transactions_list = [
                tx for tx in transactions_list
                if query in str(tx.get("hash", "")).lower()
                or query in str((tx.get("transaction") or {}).get("sender", "")).lower()
                or query in str((tx.get("transaction") or {}).get("recipient", "")).lower()
                or query in str((tx.get("transaction") or {}).get("address", "")).lower()
            ]

        if tx_type:
            transactions_list = [
                tx for tx in transactions_list
                if (tx.get("transaction") or {}).get("type") == tx_type
            ]

        total_transactions = len(transactions_list)
        page_size = 20
        total_pages = max(1, (total_transactions + page_size - 1) // page_size)
        page = min(page, total_pages)

        start = (page - 1) * page_size

        context = {
            "transactions": transactions_list[start:start + page_size],
            "page": page,
            "total_pages": total_pages,
            "total_transactions": total_transactions,
            "search_query": search_query,
            "selected_type": tx_type,
            "error": None,
        }

    except (ValueError, TMCClientError) as exc:
        context = {
            "transactions": [],
            "page": 1,
            "total_pages": 1,
            "total_transactions": 0,
            "search_query": search_query,
            "selected_type": tx_type,
            "error": str(exc),
        }

    return render(
        request,
        "administration/transactions.html",
        context,
    )

@admin_required
def accounts(request):
    try:
        data = get_accounts_data()
        error = None

    except (ValueError, TMCClientError) as exc:
        data = {
            "accounts": [],
            "total_accounts": 0,
            "total_supply": "0.00",
        }
        error = str(exc)

    return render(
        request,
        "administration/accounts.html",
        {
            **data,
            "error": error,
        },
    )

@admin_required
def network(request):
    validators_config = [
        {
            "name": "validator1",
            "moniker": "TMC Validator 1",
            "rpc_url": "http://127.0.0.1:26657",
        },
        {
            "name": "validator2",
            "moniker": "TMC Validator 2",
            "rpc_url": "http://127.0.0.1:26667",
        },
        {
            "name": "validator3",
            "moniker": "TMC Validator 3",
            "rpc_url": "http://127.0.0.1:26677",
        },
        {
            "name": "validator4",
            "moniker": "TMC Validator 4",
            "rpc_url": "http://127.0.0.1:26687",
        },
    ]

    validators = []

    for config in validators_config:
        validator = {
            **config,
            "connected": False,
            "chain_id": "—",
            "node_id": "—",
            "node_version": "—",
            "latest_height": 0,
            "latest_block_hash": "—",
            "latest_app_hash": "—",
            "latest_block_time": "—",
            "catching_up": None,
            "validator_address": "—",
            "voting_power": "—",
            "error": None,
        }

        try:
            client = TMCRPCClient(
                rpc_url=config["rpc_url"],
                timeout=5,
            )

            status = client.get_status()

            node_info = status.get("node_info", {})
            sync_info = status.get("sync_info", {})
            validator_info = status.get("validator_info", {})

            validator.update({
                "connected": True,
                "chain_id": node_info.get("network", "—"),
                "node_id": node_info.get("id", "—"),
                "moniker": node_info.get(
                    "moniker",
                    config["moniker"],
                ),
                "node_version": node_info.get("version", "—"),
                "latest_height": int(
                    sync_info.get("latest_block_height", 0)
                ),
                "latest_block_hash": sync_info.get(
                    "latest_block_hash", "—"
                ),
                "latest_app_hash": sync_info.get(
                    "latest_app_hash", "—"
                ),
                "latest_block_time": sync_info.get(
                    "latest_block_time", "—"
                ),
                "catching_up": sync_info.get(
                    "catching_up", False
                ),
                "validator_address": validator_info.get(
                    "address", "—"
                ),
                "voting_power": validator_info.get(
                    "voting_power", "—"
                ),
            })

        except Exception as exc:
            validator["error"] = str(exc)

        validators.append(validator)

    connected_count = sum(
        1 for validator in validators
        if validator["connected"]
    )

    offline_count = len(validators) - connected_count

    online_validators = [
        validator for validator in validators
        if validator["connected"]
    ]

    heights = {
        validator["latest_height"]
        for validator in online_validators
    }

    app_hashes = {
        validator["latest_app_hash"]
        for validator in online_validators
        if validator["latest_app_hash"] != "—"
    }

    block_hashes = {
        validator["latest_block_hash"]
        for validator in online_validators
        if validator["latest_block_hash"] != "—"
    }

    network_consistent = (
        len(online_validators) > 0
        and len(heights) == 1
        and len(app_hashes) <= 1
        and len(block_hashes) <= 1
    )

    context = {
        "validators": validators,
        "total_validators": len(validators),
        "connected_count": connected_count,
        "offline_count": offline_count,
        "network_consistent": network_consistent,
        "latest_height": max(heights) if heights else 0,
    }

    return render(
        request,
        "administration/network.html",
        context,
    )


@admin_required
def token_management(request):
    try:
        data = get_token_data()
        error = None

    except (ValueError, TMCClientError) as exc:
        data = {
            "token_name": "TMC",
            "token_symbol": "TMC",
            "decimals": 2,
            "unit": 100,
            "max_supply": "0.00",
            "circulating_supply": "0.00",
            "remaining_supply": "0.00",
            "total_minted": "0.00",
            "account_count": 0,
            "mint_transactions": [],
            "mint_count": 0,
            "supply_percentage": 0,
        }
        error = str(exc)

    return render(
        request,
        "administration/token.html",
        {
            **data,
            "error": error,
        },
    )

@admin_required
def system_logs(request):
    data = get_system_logs()

    selected_level = request.GET.get("level", "").upper()

    logs = data["logs"]

    if selected_level:
        logs = [
            log for log in logs
            if log["level"] == selected_level
        ]

    return render(
        request,
        "administration/logs.html",
        {
            **data,
            "logs": logs,
            "selected_level": selected_level,
        },
    )

@admin_required
def settings(request):
    network_settings = {
        "chain_id": "tmc-mainnet-1",
        "rpc_url": "http://127.0.0.1:26657",
        "abci_port": 26658,
        "consensus": "CometBFT",
        "validators": 4,
        "blockchain_decimals": 2,
        "max_supply": "1,000,000,000 TMC",
    }

    try:
        client = TMCRPCClient(
            rpc_url=network_settings["rpc_url"],
            timeout=5,
        )
        status = client.get_status()
        node_info = status.get("node_info", {})
        sync_info = status.get("sync_info", {})

        network_settings["connected"] = True
        network_settings["node_version"] = node_info.get(
            "version", "—"
        )
        network_settings["latest_height"] = sync_info.get(
            "latest_block_height", "0"
        )

    except TMCClientError as exc:
        network_settings["connected"] = False
        network_settings["node_version"] = "—"
        network_settings["latest_height"] = "—"
        network_settings["error"] = str(exc)

    return render(
        request,
        "administration/settings.html",
        {
            "network_settings": network_settings,
            "django_version": django.get_version(),
            "debug_mode": django_settings.DEBUG,
        },
    )

def section(request, title, description):
    return render(request, "administration/section.html", {
        "title": title,
        "description": description,
    })
