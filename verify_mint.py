
import base64
import json
import urllib.request

RECIPIENT = "tmc_23ddfdfe21c8dc1495e376cf3401f505d2fedaa8"

VALIDATORS = {
    "Validator 1": 26657,
    "Validator 2": 26667,
    "Validator 3": 26677,
    "Validator 4": 26687,
}


def get_state(port):
    url = (
        f"http://127.0.0.1:{port}/abci_query"
        '?path=%22/state%22&prove=false'
    )

    with urllib.request.urlopen(url, timeout=5) as response:
        result = json.loads(response.read())

    query_result = result["result"]["response"]

    if query_result["code"] != 0:
        raise RuntimeError(query_result.get("log", "Query failed"))

    return json.loads(
        base64.b64decode(query_result["value"])
    )


def main():
    hashes = []

    for name, port in VALIDATORS.items():
        print(f"\n--- {name} ---")

        try:
            state = get_state(port)
            account = state["accounts"].get(RECIPIENT)

            if account is None:
                raise RuntimeError("Recipient account not found")

            balance = account["balance_minor"] / 100
            total_supply = state["total_supply_minor"] / 100
            max_supply = state["max_supply_minor"] / 100

            print("Height:", state["height"])
            print("App hash:", state["app_hash"])
            print("Recipient balance:", balance, "TMC")
            print("Total supply:", total_supply, "TMC")
            print("Maximum supply:", max_supply, "TMC")
            print("Issuer nonce:", state["issuer_nonce"])

            hashes.append(state["app_hash"])

        except Exception as exc:
            print("ERROR:", exc)

    print("\n--- SYNC CHECK ---")

    if len(hashes) == 4 and len(set(hashes)) == 1:
        print("SUCCESS: All four validators have identical app_hash.")
    else:
        print("WARNING: Validator states differ or some queries failed.")


if __name__ == "__main__":
    main()
