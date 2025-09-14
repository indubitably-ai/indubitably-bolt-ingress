"""
Unit tests for macaroon claims parsing and validation
"""
import pytest
import time
import base64
import json
import sys
import os

# Add the api directory to the path so we can import modules
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'api'))

from macaroon_claims import (
    MacaroonClaims, MacaroonParser, L402Validator, 
    REQUIRED_CAVEATS
)


class TestMacaroonClaims:
    """Test cases for MacaroonClaims dataclass."""
    
    def test_valid_claims(self):
        """Test creating valid macaroon claims."""
        claims = MacaroonClaims(
            path="/v1/echo",
            price_msat=3000,
            req_hash="abc123",
            exp=int(time.time()) + 300,
            iat=int(time.time()),
            invoice_hash="def456"
        )
        
        assert claims.is_valid() is True
        assert claims.is_expired() is False
    
    def test_missing_required_claims(self):
        """Test that missing required claims make macaroon invalid."""
        # Missing path
        claims = MacaroonClaims(
            price_msat=3000,
            req_hash="abc123",
            exp=int(time.time()) + 300
        )
        assert claims.is_valid() is False
        
        # Missing price_msat
        claims = MacaroonClaims(
            path="/v1/echo",
            req_hash="abc123",
            exp=int(time.time()) + 300
        )
        assert claims.is_valid() is False
        
        # Missing req_hash
        claims = MacaroonClaims(
            path="/v1/echo",
            price_msat=3000,
            exp=int(time.time()) + 300
        )
        assert claims.is_valid() is False
        
        # Missing exp
        claims = MacaroonClaims(
            path="/v1/echo",
            price_msat=3000,
            req_hash="abc123"
        )
        assert claims.is_valid() is False
    
    def test_expired_claims(self):
        """Test detection of expired macaroons."""
        # Expired macaroon
        claims = MacaroonClaims(
            path="/v1/echo",
            price_msat=3000,
            req_hash="abc123",
            exp=int(time.time()) - 100  # Expired 100 seconds ago
        )
        
        assert claims.is_expired() is True
        
        # Valid macaroon
        claims = MacaroonClaims(
            path="/v1/echo",
            price_msat=3000,
            req_hash="abc123",
            exp=int(time.time()) + 300  # Expires in 300 seconds
        )
        
        assert claims.is_expired() is False
    
    def test_matches_request(self):
        """Test request matching functionality."""
        claims = MacaroonClaims(
            path="/v1/echo",
            price_msat=3000,
            req_hash="abc123",
            exp=int(time.time()) + 300
        )
        
        # Matching request
        assert claims.matches_request("/v1/echo", "abc123") is True
        
        # Non-matching path
        assert claims.matches_request("/v1/summarize", "abc123") is False
        
        # Non-matching hash
        assert claims.matches_request("/v1/echo", "def456") is False
        
        # Expired macaroon should not match
        expired_claims = MacaroonClaims(
            path="/v1/echo",
            price_msat=3000,
            req_hash="abc123",
            exp=int(time.time()) - 100
        )
        assert expired_claims.matches_request("/v1/echo", "abc123") is False


class TestMacaroonParser:
    """Test cases for MacaroonParser functionality."""
    
    def test_create_and_parse_test_macaroon(self):
        """Test creating and parsing a test macaroon."""
        path = "/v1/echo"
        price_msat = 3000
        req_hash = "abc123"
        ttl_seconds = 120
        
        # Create test macaroon
        macaroon_str = MacaroonParser.create_test_macaroon(
            path, price_msat, req_hash, ttl_seconds
        )
        
        # Parse it back
        claims = MacaroonParser.parse_macaroon(macaroon_str)
        
        assert claims.path == path
        assert claims.price_msat == price_msat
        assert claims.req_hash == req_hash
        assert claims.exp is not None
        assert claims.iat is not None
    
    def test_parse_invalid_macaroon(self):
        """Test parsing invalid macaroon formats."""
        # Invalid base64
        with pytest.raises(ValueError, match="Invalid macaroon format"):
            MacaroonParser.parse_macaroon("invalid_base64!")
        
        # Valid base64 but invalid JSON
        invalid_json = base64.b64encode(b"not json").decode()
        with pytest.raises(ValueError, match="Invalid macaroon format"):
            MacaroonParser.parse_macaroon(invalid_json)
        
        # Empty string
        with pytest.raises(ValueError, match="Invalid macaroon format"):
            MacaroonParser.parse_macaroon("")
    
    def test_validate_caveats(self):
        """Test caveat validation functionality."""
        # Valid claims with all required caveats
        claims = MacaroonClaims(
            path="/v1/echo",
            price_msat=3000,
            req_hash="abc123",
            exp=int(time.time()) + 300,
            iat=int(time.time())
        )
        
        assert MacaroonParser.validate_caveats(claims, REQUIRED_CAVEATS) is True
        
        # Missing required caveat
        incomplete_claims = MacaroonClaims(
            path="/v1/echo",
            price_msat=3000,
            # Missing req_hash
            exp=int(time.time()) + 300
        )
        
        assert MacaroonParser.validate_caveats(incomplete_claims, REQUIRED_CAVEATS) is False
    
    def test_extract_caveats(self):
        """Test extracting caveats from macaroon."""
        macaroon_str = MacaroonParser.create_test_macaroon(
            "/v1/echo", 3000, "abc123", 120, "invoice_hash_123"
        )
        
        caveats = MacaroonParser.extract_caveats(macaroon_str)
        
        assert caveats["path"] == "/v1/echo"
        assert caveats["price_msat"] == 3000
        assert caveats["req_hash"] == "abc123"
        assert caveats["invoice_hash"] == "invoice_hash_123"
        assert "exp" in caveats
        assert "iat" in caveats
    
    def test_macaroon_expiration_timing(self):
        """Test that macaroon expiration timing is correct."""
        ttl_seconds = 60
        start_time = time.time()
        
        macaroon_str = MacaroonParser.create_test_macaroon(
            "/v1/echo", 3000, "abc123", ttl_seconds
        )
        
        claims = MacaroonParser.parse_macaroon(macaroon_str)
        
        # Check that expiration is approximately correct
        expected_exp = start_time + ttl_seconds
        assert abs(claims.exp - expected_exp) < 2  # Allow 2 second tolerance
        
        # Check that it's not expired yet
        assert claims.is_expired() is False


class TestL402Validator:
    """Test cases for L402 authorization header validation."""
    
    def test_parse_valid_l402_header(self):
        """Test parsing valid L402 authorization header."""
        macaroon = "test_macaroon_base64"
        preimage = "test_preimage_hex"
        auth_header = f"L402 {macaroon}:{preimage}"
        
        parsed_macaroon, parsed_preimage = L402Validator.parse_l402_header(auth_header)
        
        assert parsed_macaroon == macaroon
        assert parsed_preimage == preimage
    
    def test_parse_invalid_l402_headers(self):
        """Test parsing invalid L402 authorization headers."""
        # Wrong prefix
        with pytest.raises(ValueError, match="Authorization header must start with 'L402'"):
            L402Validator.parse_l402_header("Bearer token")
        
        # Missing colon separator
        with pytest.raises(ValueError, match="L402 token must contain macaroon:preimage"):
            L402Validator.parse_l402_header("L402 macaroon_without_preimage")
        
        # Empty macaroon
        with pytest.raises(ValueError, match="Both macaroon and preimage must be non-empty"):
            L402Validator.parse_l402_header("L402 :preimage")
        
        # Empty preimage
        with pytest.raises(ValueError, match="Both macaroon and preimage must be non-empty"):
            L402Validator.parse_l402_header("L402 macaroon:")
        
        # Both empty
        with pytest.raises(ValueError, match="Both macaroon and preimage must be non-empty"):
            L402Validator.parse_l402_header("L402 :")
    
    def test_validate_l402_token_success(self):
        """Test successful L402 token validation."""
        # Create a valid test macaroon
        path = "/v1/echo"
        req_hash = "abc123"
        macaroon_str = MacaroonParser.create_test_macaroon(
            path, 3000, req_hash, 300
        )
        
        auth_header = f"L402 {macaroon_str}:preimage123"
        
        # Should validate successfully
        claims = L402Validator.validate_l402_token(
            auth_header, path, req_hash
        )
        
        assert claims.path == path
        assert claims.req_hash == req_hash
        assert claims.price_msat == 3000
    
    def test_validate_l402_token_invalid_macaroon(self):
        """Test L402 validation with invalid macaroon."""
        # Invalid base64 macaroon
        auth_header = "L402 invalid_macaroon:preimage123"
        
        with pytest.raises(ValueError, match="Invalid macaroon format"):
            L402Validator.validate_l402_token(
                auth_header, "/v1/echo", "abc123"
            )
    
    def test_validate_l402_token_expired(self):
        """Test L402 validation with expired macaroon."""
        # Create expired macaroon
        macaroon_str = MacaroonParser.create_test_macaroon(
            "/v1/echo", 3000, "abc123", -100  # Negative TTL = expired
        )
        
        auth_header = f"L402 {macaroon_str}:preimage123"
        
        with pytest.raises(ValueError, match="Macaroon has expired"):
            L402Validator.validate_l402_token(
                auth_header, "/v1/echo", "abc123"
            )
    
    def test_validate_l402_token_path_mismatch(self):
        """Test L402 validation with path mismatch."""
        macaroon_str = MacaroonParser.create_test_macaroon(
            "/v1/echo", 3000, "abc123", 300
        )
        
        auth_header = f"L402 {macaroon_str}:preimage123"
        
        # Try to use for different path
        with pytest.raises(ValueError, match="Macaroon does not match request"):
            L402Validator.validate_l402_token(
                auth_header, "/v1/summarize", "abc123"  # Wrong path
            )
    
    def test_validate_l402_token_hash_mismatch(self):
        """Test L402 validation with request hash mismatch."""
        macaroon_str = MacaroonParser.create_test_macaroon(
            "/v1/echo", 3000, "abc123", 300
        )
        
        auth_header = f"L402 {macaroon_str}:preimage123"
        
        # Try to use with different request hash
        with pytest.raises(ValueError, match="Macaroon does not match request"):
            L402Validator.validate_l402_token(
                auth_header, "/v1/echo", "def456"  # Wrong hash
            )
    
    def test_validate_l402_token_missing_claims(self):
        """Test L402 validation with incomplete macaroon claims."""
        # Create macaroon with missing required claims
        incomplete_data = {
            "path": "/v1/echo",
            # Missing price_msat, req_hash, exp
        }
        
        json_str = json.dumps(incomplete_data)
        macaroon_str = base64.b64encode(json_str.encode()).decode()
        auth_header = f"L402 {macaroon_str}:preimage123"
        
        with pytest.raises(ValueError, match="Macaroon is missing required claims"):
            L402Validator.validate_l402_token(
                auth_header, "/v1/echo", "abc123"
            )


class TestRequiredCaveats:
    """Test cases for required caveats constant."""
    
    def test_required_caveats_list(self):
        """Test that required caveats list contains expected values."""
        expected_caveats = ['path', 'price_msat', 'req_hash', 'exp']
        
        assert REQUIRED_CAVEATS == expected_caveats
        assert len(REQUIRED_CAVEATS) == 4
    
    def test_macaroon_has_required_caveats(self):
        """Test that created macaroons have all required caveats."""
        macaroon_str = MacaroonParser.create_test_macaroon(
            "/v1/echo", 3000, "abc123", 300
        )
        
        caveats = MacaroonParser.extract_caveats(macaroon_str)
        
        for required_caveat in REQUIRED_CAVEATS:
            assert required_caveat in caveats
            assert caveats[required_caveat] is not None
    
    def test_macaroon_ttl_bounds(self):
        """Test that macaroon TTL is within acceptable bounds."""
        macaroon_str = MacaroonParser.create_test_macaroon(
            "/v1/echo", 3000, "abc123", 120  # 2 minutes
        )
        
        claims = MacaroonParser.parse_macaroon(macaroon_str)
        
        # TTL should be <= 5 minutes (300 seconds)
        ttl = claims.exp - claims.iat
        assert ttl <= 300
        assert ttl > 0


if __name__ == "__main__":
    pytest.main([__file__])
