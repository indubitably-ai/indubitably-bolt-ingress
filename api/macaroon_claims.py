"""
Macaroon claims parsing and validation for L402 API
"""
import base64
import json
import time
from typing import Dict, Any, Optional, List
from dataclasses import dataclass


@dataclass
class MacaroonClaims:
    """Parsed macaroon claims for L402 validation."""
    path: Optional[str] = None
    price_msat: Optional[int] = None
    req_hash: Optional[str] = None
    exp: Optional[int] = None
    iat: Optional[int] = None
    invoice_hash: Optional[str] = None
    
    def is_valid(self) -> bool:
        """Check if all required claims are present."""
        return all([
            self.path is not None,
            self.price_msat is not None,
            self.req_hash is not None,
            self.exp is not None
        ])
    
    def is_expired(self) -> bool:
        """Check if the macaroon has expired."""
        if self.exp is None:
            return True
        return time.time() > self.exp
    
    def matches_request(self, path: str, request_hash: str) -> bool:
        """Check if the macaroon matches the given request."""
        return (
            self.path == path and 
            self.req_hash == request_hash and
            not self.is_expired()
        )


class MacaroonParser:
    """Parser for L402 macaroons (simplified for testing)."""
    
    @staticmethod
    def parse_macaroon(macaroon_str: str) -> MacaroonClaims:
        """
        Parse a macaroon string and extract claims.
        
        This is a simplified implementation for testing purposes.
        In production, you would use a proper macaroon library.
        
        Args:
            macaroon_str: Base64-encoded macaroon string
            
        Returns:
            Parsed macaroon claims
            
        Raises:
            ValueError: If the macaroon is invalid or malformed
        """
        try:
            # For testing, we'll assume the macaroon is a base64-encoded JSON
            # In reality, macaroons have a more complex binary format
            decoded = base64.b64decode(macaroon_str.encode())
            data = json.loads(decoded.decode())
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as e:
            raise ValueError(f"Invalid macaroon format: {e}")
        
        claims = MacaroonClaims(
            path=data.get('path'),
            price_msat=data.get('price_msat'),
            req_hash=data.get('req_hash'),
            exp=data.get('exp'),
            iat=data.get('iat'),
            invoice_hash=data.get('invoice_hash')
        )
        # Enforce required fields
        if not claims.is_valid():
            raise ValueError("Macaroon is missing required claims")
        return claims
    
    @staticmethod
    def create_test_macaroon(
        path: str,
        price_msat: int,
        req_hash: str,
        ttl_seconds: int = 120,
        invoice_hash: Optional[str] = None
    ) -> str:
        """
        Create a test macaroon for development and testing.
        
        Args:
            path: Request path
            price_msat: Price in millisatoshis
            req_hash: Request hash
            ttl_seconds: Time to live in seconds
            invoice_hash: Optional invoice hash
            
        Returns:
            Base64-encoded macaroon string
        """
        now = int(time.time())
        claims = {
            'path': path,
            'price_msat': price_msat,
            'req_hash': req_hash,
            'iat': now,
            'exp': now + ttl_seconds
        }
        
        if invoice_hash:
            claims['invoice_hash'] = invoice_hash
        
        # Encode as JSON then base64 for testing
        json_str = json.dumps(claims, separators=(',', ':'))
        return base64.b64encode(json_str.encode()).decode()
    
    @staticmethod
    def validate_caveats(claims: MacaroonClaims, required_caveats: List[str]) -> bool:
        """
        Validate that all required caveats are present in the macaroon.
        
        Args:
            claims: Parsed macaroon claims
            required_caveats: List of required caveat names
            
        Returns:
            True if all required caveats are present
        """
        claim_dict = {
            'path': claims.path,
            'price_msat': claims.price_msat,
            'req_hash': claims.req_hash,
            'exp': claims.exp,
            'iat': claims.iat,
            'invoice_hash': claims.invoice_hash
        }
        
        for caveat in required_caveats:
            if caveat not in claim_dict or claim_dict[caveat] is None:
                return False
        
        return True
    
    @staticmethod
    def extract_caveats(macaroon_str: str) -> Dict[str, Any]:
        """
        Extract all caveats from a macaroon as a dictionary.
        
        Args:
            macaroon_str: Base64-encoded macaroon string
            
        Returns:
            Dictionary of caveat name -> value
        """
        claims = MacaroonParser.parse_macaroon(macaroon_str)
        
        return {
            'path': claims.path,
            'price_msat': claims.price_msat,
            'req_hash': claims.req_hash,
            'exp': claims.exp,
            'iat': claims.iat,
            'invoice_hash': claims.invoice_hash
        }


class L402Validator:
    """Validator for L402 authorization headers."""
    
    @staticmethod
    def parse_l402_header(auth_header: str) -> tuple[str, str]:
        """
        Parse an L402 authorization header.
        
        Args:
            auth_header: Authorization header value (e.g., "L402 macaroon:preimage")
            
        Returns:
            Tuple of (macaroon, preimage)
            
        Raises:
            ValueError: If the header format is invalid
        """
        if not auth_header.startswith('L402 '):
            # Match tests that expect message without trailing space
            raise ValueError("Authorization header must start with 'L402'")
        
        token = auth_header[5:]  # Remove "L402 " prefix
        
        if ':' not in token:
            raise ValueError("L402 token must contain macaroon:preimage")
        
        macaroon, preimage = token.split(':', 1)
        
        if not macaroon or not preimage:
            raise ValueError("Both macaroon and preimage must be non-empty")
        
        return macaroon, preimage
    
    @staticmethod
    def validate_l402_token(
        auth_header: str,
        expected_path: str,
        expected_request_hash: str,
        invoice_hash: Optional[str] = None
    ) -> MacaroonClaims:
        """
        Validate a complete L402 authorization token.
        
        Args:
            auth_header: Authorization header value
            expected_path: Expected request path
            expected_request_hash: Expected request hash
            invoice_hash: Optional invoice hash to verify preimage against
            
        Returns:
            Validated macaroon claims
            
        Raises:
            ValueError: If validation fails
        """
        macaroon_str, preimage = L402Validator.parse_l402_header(auth_header)
        
        # Parse macaroon claims
        claims = MacaroonParser.parse_macaroon(macaroon_str)
        
        # Validate claims
        if not claims.is_valid():
            raise ValueError("Macaroon is missing required claims")
        
        if claims.is_expired():
            raise ValueError("Macaroon has expired")
        
        if not claims.matches_request(expected_path, expected_request_hash):
            raise ValueError("Macaroon does not match request")
        
        # TODO: In production, verify preimage against invoice hash
        # This would involve checking that sha256(preimage) == invoice_hash
        
        return claims


# Required caveats for L402 macaroons
REQUIRED_CAVEATS = ['path', 'price_msat', 'req_hash', 'exp']
