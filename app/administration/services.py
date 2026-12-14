from tmc_rpc_client import TMCRPCClient, TMCClientError
import logging
from pathlib import Path
from django.conf import settings

VALIDATORS = [
    {
        "name": "Validator 1",
        "rpc_url": "http://127.0.0.1:26657",
    },
    {
        "name": "Validator 2",
        "rpc_url": "http://127.0.0.1:26667",
    },
    {
        "name": "Validator 3",
        "rpc_url": "http://127.0.0.1:26677",
    },
    {
        "name": "Validator 4",
        "rpc_url": "http://127.0.0.1:26687",
    },
]


def get_validators_status():
    validators = []

    for validator in VALIDATORS:
        client = TMCRPCClient(
            rpc_url=validator["rpc_url"],
            timeout=3,
        )

        item = {
            "name": validator["name"],
            "rpc_url": validator["rpc_url"],
            "online": False,
            "height": None,
            "catching_up": None,
            "node_id": None,
            "moniker": None,
            "network": None,
            "error": None,
        }

        try:
            result = client.get_status()

            node_info = result.get("node_info", {})
            sync_info = result.get("sync_info", {})

            item.update({
                "online": True,
                "height": sync_info.get("latest_block_height"),
                "catching_up": sync_info.get("catching_up"),
                "node_id": node_info.get("id"),
                "moniker": node_info.get("moniker"),
                "network": node_info.get("network"),
            })

        except TMCClientError as exc:
            item["error"] = str(exc)

        validators.append(item)

    return validators


def get_recent_blocks(limit=10):
    """
    Soňky bloklary CometBFT torundan almak.
    """

    client = TMCRPCClient(
        rpc_url="http://127.0.0.1:26657",
        timeout=5,
    )

    status = client.get_status()

    sync_info = status.get("sync_info", {})
    latest_height = int(
        sync_info.get("latest_block_height", 0)
    )

    if latest_height < 1:
        return []

    min_height = max(1, latest_height - limit + 1)

    result = client.get_blockchain(
        min_height,
        latest_height,
    )

    blocks = []

    for block_meta in result.get("block_metas", []):
        header = block_meta.get("header", {})
        block_id = block_meta.get("block_id", {})

        blocks.append({
            "height": header.get("height"),
            "hash": block_id.get("hash"),
            "time": header.get("time"),
            "num_txs": header.get("num_txs", 0),
            "proposer": header.get("proposer_address"),
            "chain_id": header.get("chain_id"),
        })

    blocks.sort(
        key=lambda block: int(block["height"]),
        reverse=True,
    )

    return blocks

def get_blocks_page(page=1, page_size=20):
    """
    Bloklaryň sanawyny sahypalar boýunça almak.
    Tranzaksiýalaryň sany göni blok maglumatlaryndan alynýar.
    """
    client = TMCRPCClient(
        rpc_url="http://127.0.0.1:26657",
        timeout=10,
    )

    status = client.get_status()
    sync_info = status.get("sync_info", {})
    latest_height = int(sync_info.get("latest_block_height", 0))

    if latest_height < 1:
        return {
            "blocks": [],
            "page": 1,
            "total_pages": 1,
            "total_blocks": 0,
        }

    total_pages = (latest_height + page_size - 1) // page_size
    page = max(1, min(int(page), total_pages))

    max_height = latest_height - (page - 1) * page_size
    min_height = max(1, max_height - page_size + 1)

    result = client.get_blockchain(min_height, max_height)

    blocks = []

    for block_meta in result.get("block_metas", []):
        header = block_meta.get("header", {})
        height = int(header.get("height", 0))

        # Blok maglumatlaryny gönüden-göni RPC-den alýarys.
        block_result = client.get_block(height)
        block_data = block_result.get("block", {})
        data = block_data.get("data") or {}

        # Tranzaksiýalaryň hakyky sany.
        transactions = data.get("txs") or []
        tx_count = len(transactions)

        block_id = block_result.get("block_id", {})

        blocks.append({
            "height": height,
            "hash": block_id.get("hash"),
            "time": header.get("time"),
            "num_txs": tx_count,
            "proposer": header.get("proposer_address"),
            "chain_id": header.get("chain_id"),
        })

    blocks.sort(
        key=lambda item: item["height"],
        reverse=True,
    )

    return {
        "blocks": blocks,
        "page": page,
        "total_pages": total_pages,
        "total_blocks": latest_height,
    }

def get_block_details(height):
    """
    Aýratyn blok we onuň içindäki tranzaksiýalar.
    """
    client = TMCRPCClient(
        rpc_url="http://127.0.0.1:26657",
        timeout=5,
    )

    result = client.get_block(height)

    block = result.get("block", {})
    header = block.get("header", {})
    block_id = result.get("block_id", {})

    transactions = client.get_block_transactions(height)

    # Tranzaksiýalaryň ýerine ýetiriliş netijeleri
    try:
        block_results = client.get_block_results(height)
        tx_results = block_results.get("txs_results") or []
    except TMCClientError:
        tx_results = []
    
    for index, tx in enumerate(transactions):
        if index < len(tx_results):
            tx_result = tx_results[index]
            tx["result_code"] = tx_result.get("code", 0)
            tx["result_log"] = tx_result.get("log", "")
            tx["gas_wanted"] = tx_result.get("gas_wanted")
            tx["gas_used"] = tx_result.get("gas_used")
        else:
            tx["result_code"] = None
            tx["result_log"] = ""
            tx["gas_wanted"] = None
            tx["gas_used"] = None

        transaction = tx.get("transaction")

        if transaction and "amount_minor" in transaction:
            tx["amount_tmc"] = f'{transaction["amount_minor"] / 100:.2f}'
        else:
            tx["amount_tmc"] = None


    return {
        "height": int(header.get("height", height)),
        "hash": block_id.get("hash"),
        "time": header.get("time"),
        "chain_id": header.get("chain_id"),
        "num_txs": int(header.get("num_txs", 0)),
        "proposer": header.get("proposer_address"),
        "app_hash": header.get("app_hash"),
        "last_block_hash": (
            header.get("last_block_id", {}).get("hash")
        ),
        "transactions": transactions,
    }


def get_transactions_page(page=1, page_size=20):
    """
    Ähli bloklardan tranzaksiýalary ýygnamak
    we sahypalar boýunça görkezmek.
    """
    client = TMCRPCClient(
        rpc_url="http://127.0.0.1:26657",
        timeout=10,
    )

    status = client.get_status()
    sync_info = status.get("sync_info", {})
    latest_height = int(sync_info.get("latest_block_height", 0))

    all_transactions = []

    # Bloklary täzeden köne tarapa barlaýarys.
    for height in range(latest_height, 0, -1):
        block_data = get_block_details(height)

        for tx in block_data["transactions"]:
            transaction = tx.get("transaction") or {}

            amount_minor = transaction.get("amount_minor")

            tx["amount_tmc"] = (
                f"{amount_minor / 100:.2f}"
                if amount_minor is not None
                else None
            )

            tx["height"] = height
            tx["time"] = block_data["time"]

            all_transactions.append(tx)

    total_transactions = len(all_transactions)

    total_pages = max(
        1,
        (total_transactions + page_size - 1) // page_size
    )

    page = max(1, min(int(page), total_pages))

    start = (page - 1) * page_size
    end = start + page_size

    return {
        "transactions": all_transactions[start:end],
        "page": page,
        "total_pages": total_pages,
        "total_transactions": total_transactions,
    }

def get_accounts_data():
    client = TMCRPCClient(
        rpc_url="http://127.0.0.1:26657",
        timeout=10,
    )

    # Получаем состояние непосредственно из ABCI приложения
    state = client.get_chain_state()

    accounts_data = state.get("accounts", {})

    if not isinstance(accounts_data, dict):
        raise TMCClientError(
            "Blockchain ýagdaýynda hasaplaryň maglumatlary nädogry."
        )

    accounts = []
    total_balance = 0

    for address, account in accounts_data.items():
        balance_minor = int(account.get("balance_minor", 0))
        nonce = int(account.get("nonce", 0))

        total_balance += balance_minor

        accounts.append({
            "address": address,
            "balance": f"{balance_minor / 100:.2f}",
            "balance_minor": balance_minor,
            "nonce": nonce,
            "public_key": account.get("public_key", ""),
        })

    # Сортировка по балансу: от большего к меньшему
    accounts.sort(
        key=lambda item: item["balance_minor"],
        reverse=True,
    )

    return {
        "accounts": accounts,
        "total_accounts": len(accounts),
        "total_supply": f"{total_balance / 100:.2f}",
    }

def get_token_data():
    client = TMCRPCClient(
        rpc_url="http://127.0.0.1:26657",
        timeout=10,
    )

    # Блокчейннің нақты күйін алу
    state = client.get_chain_state()
    accounts = state.get("accounts", {})

    if not isinstance(accounts, dict):
        raise TMCClientError(
            "Token maglumatlaryny almak mümkin däl."
        )

    # TMC: 2 decimal places, 100 minor units = 1 TMC
    decimals = 2
    unit = 100
    max_supply_minor = 100_000_000_000

    circulating_minor = sum(
        int(account.get("balance_minor", 0))
        for account in accounts.values()
    )

    remaining_minor = max(
        0,
        max_supply_minor - circulating_minor,
    )

    # Выпущенные токены (mint) из истории блоков
    transactions_data = get_transactions_page(
        page=1,
        page_size=100000,
    )

    all_transactions = transactions_data.get(
        "transactions", []
    )

    mint_transactions = [
        tx for tx in all_transactions
        if (tx.get("transaction") or {}).get("type") == "mint"
    ]

    total_minted_minor = sum(
        int((tx.get("transaction") or {}).get("amount_minor", 0))
        for tx in mint_transactions
    )

    recent_mints = mint_transactions[:10]

    for tx in recent_mints:
        transaction = tx.get("transaction") or {}
        tx["amount_tmc"] = (
            f'{int(transaction.get("amount_minor", 0)) / unit:.2f}'
        )

    return {
        "token_name": "TMC",
        "token_symbol": "TMC",
        "decimals": decimals,
        "unit": unit,
        "max_supply": f"{max_supply_minor / unit:,.2f}",
        "circulating_supply": f"{circulating_minor / unit:,.2f}",
        "remaining_supply": f"{remaining_minor / unit:,.2f}",
        "total_minted": f"{total_minted_minor / unit:,.2f}",
        "account_count": len(accounts),
        "mint_transactions": recent_mints,
        "mint_count": len(mint_transactions),
        "supply_percentage": round(
            circulating_minor / max_supply_minor * 100,
            4,
        ) if max_supply_minor else 0,
    }

def get_system_logs():
    log_file = Path(settings.BASE_DIR) / "logs" / "tmc.log"

    if not log_file.exists():
        return {
            "logs": [],
            "total_logs": 0,
            "error": "Log faýly tapylmady.",
        }

    try:
        with log_file.open("r", encoding="utf-8") as file:
            lines = file.readlines()[-200:]

        logs = []

        for index, line in enumerate(reversed(lines)):
            line = line.strip()

            if not line:
                continue

            parts = line.split(" ", 3)

            if len(parts) >= 4:
                logs.append({
                    "id": index + 1,
                    "timestamp": f"{parts[0]} {parts[1]}",
                    "level": parts[2].upper(),
                    "message": parts[3],
                })
            else:
                logs.append({
                    "id": index + 1,
                    "timestamp": "—",
                    "level": "INFO",
                    "message": line,
                })

        return {
            "logs": logs,
            "total_logs": len(logs),
            "error": None,
        }

    except OSError as exc:
        return {
            "logs": [],
            "total_logs": 0,
            "error": str(exc),
        }
