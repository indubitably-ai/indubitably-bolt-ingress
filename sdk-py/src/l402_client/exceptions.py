"""
L402 Client Exceptions
"""

class L402Error(Exception):
    """Base exception for L402 client errors"""
    pass

class PaymentError(L402Error):
    """Raised when payment fails"""
    pass

class WalletError(L402Error):
    """Raised when wallet operations fail"""
    pass

class AuthenticationError(L402Error):
    """Raised when L402 authentication fails"""
    pass

class InvoiceError(PaymentError):
    """Raised when invoice operations fail"""
    pass
