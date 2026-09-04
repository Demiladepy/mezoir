"""Mezo testnet Web3 client with POA extraData middleware (web3 6.x / 7.x)."""

from web3 import Web3


def inject_poa_middleware(w3: Web3) -> None:
    # web3 6.20+ / Python 3.14 builds often omit this from web3.middleware.__init__
    try:
        from web3.middleware.proof_of_authority import ExtraDataToPOAMiddleware
    except ImportError:
        from web3.middleware import ExtraDataToPOAMiddleware
    w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)


def make_http_web3(rpc_url: str) -> Web3:
    w3 = Web3(Web3.HTTPProvider(rpc_url))
    inject_poa_middleware(w3)
    return w3


class TransactionReverted(RuntimeError):
    """
    A transaction was mined with status 0.

    This exists because the opposite -- treating any mined transaction as a success --
    silently reported reverted gauge votes as cast, complete with an explorer link, for
    the whole of v0.1. Never infer success from the presence of a receipt.
    """

    def __init__(self, tx_hash: str, receipt) -> None:
        self.tx_hash = tx_hash
        self.receipt = receipt
        gas_used = receipt.get("gasUsed")
        # gasUsed landing exactly on the limit is the signature of out-of-gas rather
        # than a require(), and the two want very different fixes.
        out_of_gas = gas_used is not None and gas_used == receipt.get("gas")
        super().__init__(
            f"transaction {tx_hash} reverted (status 0, gasUsed={gas_used}"
            f"{', consumed the entire gas limit -- likely out of gas' if out_of_gas else ''})"
        )


def wait_for_success(w3: Web3, tx_hash, timeout: int = 120):
    """
    Wait for a receipt and require status 1, raising TransactionReverted otherwise.

    Use this instead of wait_for_transaction_receipt anywhere the caller goes on to
    report the transaction as having worked.
    """
    receipt = w3.eth.wait_for_transaction_receipt(tx_hash, timeout=timeout)
    if receipt.get("status") != 1:
        as_hex = tx_hash.hex() if hasattr(tx_hash, "hex") else str(tx_hash)
        if not as_hex.startswith("0x"):
            as_hex = "0x" + as_hex
        raise TransactionReverted(as_hex, receipt)
    return receipt
