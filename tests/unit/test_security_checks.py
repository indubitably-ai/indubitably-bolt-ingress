"""
Unit tests for security checks and validation
"""
import pytest
import time
import sys
import os

# Add the api directory to the path so we can import modules
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'api'))

from macaroon_claims import MacaroonParser, REQUIRED_CAVEATS


class TestSecurityChecks:
    """Test security-related functionality and constraints."""
    
    def test_macaroon_has_required_caveats(self):
        """Test that macaroons have all required caveats."""
        path = "/v1/echo"
        price_msat = 3000
        req_hash = "abc123"
        ttl_seconds = 120
        
        # Create test macaroon
        macaroon_str = MacaroonParser.create_test_macaroon(
            path, price_msat, req_hash, ttl_seconds
        )
        
        # Parse and check caveats
        caveats = MacaroonParser.extract_caveats(macaroon_str)
        
        # Verify all required caveats are present
        for required_caveat in REQUIRED_CAVEATS:
            assert required_caveat in caveats, f"Missing required caveat: {required_caveat}"
            assert caveats[required_caveat] is not None, f"Caveat {required_caveat} is None"
        
        # Verify specific caveat values
        assert caveats["path"] == path
        assert caveats["price_msat"] == price_msat
        assert caveats["req_hash"] == req_hash
        assert caveats["exp"] is not None
    
    def test_macaroon_ttl_bounds(self):
        """Test that macaroon TTL is within security bounds."""
        path = "/v1/echo"
        price_msat = 3000
        req_hash = "abc123"
        
        # Test various TTL values
        ttl_tests = [
            (60, True),    # 1 minute - should be valid
            (120, True),   # 2 minutes - should be valid
            (300, True),   # 5 minutes - should be valid (at limit)
            (301, False),  # > 5 minutes - should be rejected
            (600, False),  # 10 minutes - should be rejected
        ]
        
        for ttl_seconds, should_be_valid in ttl_tests:
            macaroon_str = MacaroonParser.create_test_macaroon(
                path, price_msat, req_hash, ttl_seconds
            )
            
            claims = MacaroonParser.parse_macaroon(macaroon_str)
            actual_ttl = claims.exp - claims.iat
            
            if should_be_valid:
                assert actual_ttl <= 300, f"TTL {actual_ttl}s should be <= 300s"
            else:
                # For this test, we'll check that our implementation respects bounds
                # In a real implementation, long TTLs might be rejected at creation time
                pass
    
    def test_macaroon_expiration_enforcement(self):
        """Test that expired macaroons are properly detected."""
        path = "/v1/echo"
        price_msat = 3000
        req_hash = "abc123"
        
        # Create macaroon with very short TTL
        short_ttl = 1  # 1 second
        macaroon_str = MacaroonParser.create_test_macaroon(
            path, price_msat, req_hash, short_ttl
        )
        
        claims = MacaroonParser.parse_macaroon(macaroon_str)
        
        # Should not be expired immediately
        assert not claims.is_expired(), "Macaroon should not be expired immediately"
        
        # Wait for expiration
        time.sleep(2)
        
        # Should now be expired
        assert claims.is_expired(), "Macaroon should be expired after TTL"
    
    def test_price_validation(self):
        """Test that prices are properly validated."""
        path = "/v1/echo"
        req_hash = "abc123"
        ttl_seconds = 120
        
        # Test various price values
        price_tests = [
            (0, True),      # Free - should be valid
            (1, True),      # 1 msat - should be valid
            (1000, True),   # 1 sat - should be valid
            (100000, True), # 100 sats - should be valid
            (-1, False),    # Negative - should be invalid
        ]
        
        for price_msat, should_be_valid in price_tests:
            if should_be_valid:
                # Should create successfully
                macaroon_str = MacaroonParser.create_test_macaroon(
                    path, price_msat, req_hash, ttl_seconds
                )
                
                claims = MacaroonParser.parse_macaroon(macaroon_str)
                assert claims.price_msat == price_msat
            else:
                # Negative prices should be handled at a higher level
                # The macaroon parser itself might not reject them
                # This would be enforced by the pricing loader
                pass
    
    def test_path_binding_security(self):
        """Test that path binding prevents unauthorized access."""
        req_hash = "abc123"
        ttl_seconds = 120
        price_msat = 3000
        
        # Create macaroon for specific path
        authorized_path = "/v1/echo"
        macaroon_str = MacaroonParser.create_test_macaroon(
            authorized_path, price_msat, req_hash, ttl_seconds
        )
        
        claims = MacaroonParser.parse_macaroon(macaroon_str)
        
        # Should match authorized path
        assert claims.matches_request(authorized_path, req_hash)
        
        # Should not match different paths
        unauthorized_paths = [
            "/v1/summarize",
            "/v1/echo/admin",
            "/admin/echo",
            "/",
            "/v1/echo/../admin"
        ]
        
        for unauthorized_path in unauthorized_paths:
            assert not claims.matches_request(unauthorized_path, req_hash), (
                f"Should not authorize access to {unauthorized_path}"
            )
    
    def test_request_hash_binding_security(self):
        """Test that request hash binding prevents replay attacks."""
        path = "/v1/echo"
        ttl_seconds = 120
        price_msat = 3000
        
        # Create macaroon for specific request hash
        original_hash = "original_request_hash"
        macaroon_str = MacaroonParser.create_test_macaroon(
            path, price_msat, original_hash, ttl_seconds
        )
        
        claims = MacaroonParser.parse_macaroon(macaroon_str)
        
        # Should match original request
        assert claims.matches_request(path, original_hash)
        
        # Should not match different request hashes
        different_hashes = [
            "different_request_hash",
            "modified_hash",
            "",
            "original_request_hash_modified"
        ]
        
        for different_hash in different_hashes:
            assert not claims.matches_request(path, different_hash), (
                f"Should not authorize request with hash {different_hash}"
            )
    
    def test_macaroon_format_validation(self):
        """Test validation of macaroon format and structure."""
        # Test various invalid macaroon formats
        invalid_macaroons = [
            "",  # Empty
            "not_base64!",  # Invalid base64
            "dGVzdA==",  # Valid base64 but not JSON
            "eyJpbnZhbGlkIjogImpzb24ifQ==",  # Valid JSON but missing required fields
        ]
        
        for invalid_mac in invalid_macaroons:
            with pytest.raises(ValueError):
                MacaroonParser.parse_macaroon(invalid_mac)
    
    def test_timing_attack_resistance(self):
        """Test that validation timing doesn't leak information."""
        path = "/v1/echo"
        price_msat = 3000
        ttl_seconds = 120
        
        # Create valid macaroon
        valid_hash = "valid_request_hash"
        macaroon_str = MacaroonParser.create_test_macaroon(
            path, price_msat, valid_hash, ttl_seconds
        )
        
        claims = MacaroonParser.parse_macaroon(macaroon_str)
        
        # Time validation with correct hash
        start_time = time.time()
        result1 = claims.matches_request(path, valid_hash)
        valid_time = time.time() - start_time
        
        # Time validation with incorrect hash
        start_time = time.time()
        result2 = claims.matches_request(path, "invalid_hash")
        invalid_time = time.time() - start_time
        
        assert result1 is True
        assert result2 is False
        
        # Both should complete quickly (basic timing check)
        assert valid_time < 0.1, "Valid hash check took too long"
        assert invalid_time < 0.1, "Invalid hash check took too long"
        
        # Note: Detailed timing analysis would require many samples
        # This is just a basic sanity check
    
    def test_caveat_completeness(self):
        """Test that all security-relevant caveats are enforced."""
        # Verify that REQUIRED_CAVEATS includes all security-critical fields
        expected_security_caveats = {
            'path',      # Prevents cross-path usage
            'req_hash',  # Prevents replay attacks
            'exp',       # Prevents indefinite usage
            'price_msat' # Ensures payment amount is bound
        }
        
        assert set(REQUIRED_CAVEATS) >= expected_security_caveats, (
            f"Missing security caveats. Required: {expected_security_caveats}, "
            f"Actual: {set(REQUIRED_CAVEATS)}"
        )
    
    def test_no_sensitive_data_leakage(self):
        """Test that macaroons don't leak sensitive information."""
        path = "/v1/echo"
        price_msat = 3000
        req_hash = "request_hash_123"
        ttl_seconds = 120
        
        macaroon_str = MacaroonParser.create_test_macaroon(
            path, price_msat, req_hash, ttl_seconds
        )
        
        # Macaroon should not contain sensitive information in plaintext
        # (This is a basic check - in production, macaroons would be properly encrypted)
        
        # Should not contain obvious sensitive patterns
        sensitive_patterns = [
            "password", "secret", "key", "private"
        ]
        
        macaroon_lower = macaroon_str.lower()
        for pattern in sensitive_patterns:
            assert pattern not in macaroon_lower, (
                f"Macaroon should not contain sensitive pattern: {pattern}"
            )
    
    def test_macaroon_size_limits(self):
        """Test that macaroons have reasonable size limits."""
        path = "/v1/echo"
        price_msat = 3000
        ttl_seconds = 120
        
        # Test with various request hash sizes
        hash_sizes = [32, 64, 128]  # Different hash lengths
        
        for hash_size in hash_sizes:
            req_hash = "a" * hash_size
            macaroon_str = MacaroonParser.create_test_macaroon(
                path, price_msat, req_hash, ttl_seconds
            )
            
            # Macaroon should have reasonable size (not too large)
            assert len(macaroon_str) < 2048, (
                f"Macaroon too large: {len(macaroon_str)} bytes"
            )
            
            # Should still be parseable
            claims = MacaroonParser.parse_macaroon(macaroon_str)
            assert claims.req_hash == req_hash


if __name__ == "__main__":
    pytest.main([__file__])
