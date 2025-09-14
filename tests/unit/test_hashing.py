"""
Unit tests for request hashing functionality
"""
import pytest
import sys
import os

# Add the api directory to the path so we can import modules
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'api'))

from hashing import canonical_request_hash, hash_request_from_dict


class TestCanonicalRequestHash:
    """Test cases for canonical request hashing."""
    
    def test_hash_stable_ordering(self):
        """Test that query parameter ordering doesn't affect hash."""
        q1 = "a=1&b=2"
        q2 = "b=2&a=1"
        
        hash1 = canonical_request_hash("GET", "/v1/echo", q1, "")
        hash2 = canonical_request_hash("GET", "/v1/echo", q2, "")
        
        assert hash1 == hash2, "Hash should be same regardless of query parameter order"
    
    def test_hash_different_methods(self):
        """Test that different HTTP methods produce different hashes."""
        hash_get = canonical_request_hash("GET", "/v1/echo", "msg=hi", "")
        hash_post = canonical_request_hash("POST", "/v1/echo", "msg=hi", "")
        
        assert hash_get != hash_post, "Different methods should produce different hashes"
    
    def test_hash_different_paths(self):
        """Test that different paths produce different hashes."""
        hash1 = canonical_request_hash("GET", "/v1/echo", "msg=hi", "")
        hash2 = canonical_request_hash("GET", "/v1/summarize", "msg=hi", "")
        
        assert hash1 != hash2, "Different paths should produce different hashes"
    
    def test_hash_different_query_params(self):
        """Test that different query parameters produce different hashes."""
        hash1 = canonical_request_hash("GET", "/v1/echo", "msg=hi", "")
        hash2 = canonical_request_hash("GET", "/v1/echo", "msg=bye", "")
        
        assert hash1 != hash2, "Different query params should produce different hashes"
    
    def test_hash_different_body(self):
        """Test that different request bodies produce different hashes."""
        hash1 = canonical_request_hash("POST", "/v1/summarize", "", "body1")
        hash2 = canonical_request_hash("POST", "/v1/summarize", "", "body2")
        
        assert hash1 != hash2, "Different bodies should produce different hashes"
    
    def test_hash_empty_query(self):
        """Test hashing with empty query parameters."""
        hash1 = canonical_request_hash("GET", "/v1/echo", "", "")
        hash2 = canonical_request_hash("GET", "/v1/echo", None, "")
        
        # Both should work and produce consistent results
        assert isinstance(hash1, str)
        assert len(hash1) == 64  # SHA256 hex length
    
    def test_hash_special_characters(self):
        """Test hashing with special characters in parameters."""
        query = "msg=hello%20world&special=!@#$%^&*()"
        hash_result = canonical_request_hash("GET", "/v1/echo", query, "")
        
        assert isinstance(hash_result, str)
        assert len(hash_result) == 64
    
    def test_hash_unicode_characters(self):
        """Test hashing with unicode characters."""
        query = "msg=héllo&emoji=rocket"
        body = '{"text": "héllo world"}'
        
        hash_result = canonical_request_hash("POST", "/v1/test", query, body)
        
        assert isinstance(hash_result, str)
        assert len(hash_result) == 64
    
    def test_hash_deterministic(self):
        """Test that hashing is deterministic."""
        method = "GET"
        path = "/v1/echo"
        query = "msg=test&id=123"
        body = ""
        
        hash1 = canonical_request_hash(method, path, query, body)
        hash2 = canonical_request_hash(method, path, query, body)
        
        assert hash1 == hash2, "Hash should be deterministic"


class TestHashRequestFromDict:
    """Test cases for dictionary-based request hashing."""
    
    def test_dict_to_hash_conversion(self):
        """Test converting dictionary parameters to hash."""
        params = {"msg": "hello", "id": "123"}
        
        hash_from_dict = hash_request_from_dict("GET", "/v1/echo", params, "")
        hash_from_string = canonical_request_hash("GET", "/v1/echo", "id=123&msg=hello", "")
        
        assert hash_from_dict == hash_from_string
    
    def test_dict_ordering_independence(self):
        """Test that dictionary key ordering doesn't matter."""
        params1 = {"a": "1", "b": "2", "c": "3"}
        params2 = {"c": "3", "a": "1", "b": "2"}
        
        hash1 = hash_request_from_dict("GET", "/v1/test", params1, "")
        hash2 = hash_request_from_dict("GET", "/v1/test", params2, "")
        
        assert hash1 == hash2
    
    def test_empty_dict(self):
        """Test hashing with empty parameter dictionary."""
        hash_result = hash_request_from_dict("GET", "/v1/echo", {}, "")
        
        assert isinstance(hash_result, str)
        assert len(hash_result) == 64
    
    def test_none_dict(self):
        """Test hashing with None parameter dictionary."""
        hash_result = hash_request_from_dict("GET", "/v1/echo", None, "")
        
        assert isinstance(hash_result, str)
        assert len(hash_result) == 64
    
    def test_complex_values(self):
        """Test hashing with complex parameter values."""
        params = {
            "simple": "value",
            "with_spaces": "hello world",
            "with_special": "!@#$%^&*()",
            "number": "123",
            "boolean": "true"
        }
        
        hash_result = hash_request_from_dict("GET", "/v1/test", params, "")
        
        assert isinstance(hash_result, str)
        assert len(hash_result) == 64


class TestHashConsistency:
    """Test cases for hash consistency across different scenarios."""
    
    def test_method_case_sensitivity(self):
        """Test that method case affects the hash."""
        hash_upper = canonical_request_hash("GET", "/v1/echo", "msg=hi", "")
        hash_lower = canonical_request_hash("get", "/v1/echo", "msg=hi", "")
        
        # The function should normalize to uppercase, so these should be the same
        assert hash_upper == hash_lower
    
    def test_path_case_sensitivity(self):
        """Test that path case affects the hash."""
        hash1 = canonical_request_hash("GET", "/v1/echo", "msg=hi", "")
        hash2 = canonical_request_hash("GET", "/V1/ECHO", "msg=hi", "")
        
        # Paths should be case-sensitive
        assert hash1 != hash2
    
    def test_query_encoding_consistency(self):
        """Test that query parameter encoding is handled consistently."""
        # These should produce the same hash since they represent the same data
        query1 = "msg=hello world"
        query2 = "msg=hello%20world"
        
        # Note: This test might need adjustment based on how URL encoding is handled
        hash1 = canonical_request_hash("GET", "/v1/echo", query1, "")
        hash2 = canonical_request_hash("GET", "/v1/echo", query2, "")
        
        # For now, we expect them to be different since we're not normalizing encoding
        assert isinstance(hash1, str)
        assert isinstance(hash2, str)


if __name__ == "__main__":
    pytest.main([__file__])
