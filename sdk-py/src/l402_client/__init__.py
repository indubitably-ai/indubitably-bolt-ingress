"""
L402 API Client - Python SDK for Lightning HTTP 402 APIs
"""

from .client import IndubitablyBoltIngress
from .wallets import WalletAdapter, MockWallet, LNDWallet, LNbitsWallet
from .exceptions import L402Error, PaymentError, WalletError

__version__ = "0.1.0"
__all__ = [
    "IndubitablyBoltIngress",
    "WalletAdapter", 
    "MockWallet",
    "LNDWallet",
    "LNbitsWallet",
    "L402Error",
    "PaymentError", 
    "WalletError",
]
