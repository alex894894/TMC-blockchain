from administration.services import get_block_details

block = get_block_details(26)

print("Block height:", block["height"])
print("Transactions count:", len(block["transactions"]))
print("Transactions:", block["transactions"])