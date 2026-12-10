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
