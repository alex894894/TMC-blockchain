from tmc_rpc_client import TMCRPCClient, TMCClientError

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