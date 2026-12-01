"""Read the display units for the REVV trades at the route's block."""

from snapshot import DATA_DIR, Rpc


ADDRESS = "0x557b933a7c2c45672b610f8954a3deb39a51a8ca"  # PF-482


def read_metadata(block, rpc_url=None, offline=False):
    rpc = Rpc(rpc_url, DATA_DIR / f"metadata-{block}", offline=offline)
    symbol_hex, decimals_hex = rpc.eth_calls(
        [(ADDRESS, "0x95d89b41"), (ADDRESS, "0x313ce567")], block
    )
    symbol = bytes.fromhex(symbol_hex[2:])
    if len(symbol) < 64 or int.from_bytes(symbol[:32], "big") != 32:
        raise ValueError("Invalid ABI string for token symbol")
    size = int.from_bytes(symbol[32:64], "big")
    if len(symbol) != 64 + (size + 31) // 32 * 32 or any(symbol[64 + size:]):
        raise ValueError("Invalid length or padding for token symbol")
    if len(decimals_hex) != 66 or int(decimals_hex, 16) > 255:
        raise ValueError("Invalid ABI uint8 for token decimals")
    return symbol[64:64 + size].decode(), int(decimals_hex, 16)
