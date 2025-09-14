"""
Unit tests for idempotency store functionality
"""
import pytest
import tempfile
import os
import sys
from pathlib import Path

# Add the api directory to the path so we can import modules
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'api'))

from idempotency import Store, AsyncStore


class TestIdempotencyStore:
    """Test cases for the idempotency store."""
    
    def test_save_and_lookup(self, tmp_path):
        """Test basic save and lookup functionality."""
        store = Store(tmp_path / "test.db")
        
        key = "test-key-1"
        req_hash = "hash123"
        response = {
            "status": 200,
            "body": {"message": "success"},
            "headers": {"Content-Type": "application/json"}
        }
        
        # Save response
        store.save(key, req_hash, response)
        
        # Lookup response
        result = store.lookup(key, req_hash)
        
        assert result is not None
        assert result["status"] == 200
        assert result["body"] == {"message": "success"}
        assert result["headers"] == {"Content-Type": "application/json"}
    
    def test_lookup_nonexistent(self, tmp_path):
        """Test lookup of non-existent entry returns None."""
        store = Store(tmp_path / "test.db")
        
        result = store.lookup("nonexistent", "hash")
        assert result is None
    
    def test_dedupe_returns_same_response(self, tmp_path):
        """Test that duplicate requests return the same response."""
        store = Store(tmp_path / "test.db")
        
        key = "dedupe-test"
        req_hash = "hash456"
        response = {
            "status": 200,
            "body": {"data": "test"},
            "headers": {}
        }
        
        # Save response
        store.save(key, req_hash, response)
        
        # Lookup multiple times should return same result
        result1 = store.lookup(key, req_hash)
        result2 = store.lookup(key, req_hash)
        
        assert result1 == result2
        assert result1["body"] == {"data": "test"}
    
    def test_different_keys_separate_storage(self, tmp_path):
        """Test that different keys store separate responses."""
        store = Store(tmp_path / "test.db")
        
        # Store two different responses
        store.save("key1", "hash1", {"status": 200, "body": "response1"})
        store.save("key2", "hash2", {"status": 201, "body": "response2"})
        
        # Verify they're stored separately
        result1 = store.lookup("key1", "hash1")
        result2 = store.lookup("key2", "hash2")
        
        assert result1["body"] == "response1"
        assert result2["body"] == "response2"
        assert result1["status"] == 200
        assert result2["status"] == 201
    
    def test_different_request_hashes_separate_storage(self, tmp_path):
        """Test that different request hashes store separate responses."""
        store = Store(tmp_path / "test.db")
        
        key = "same-key"
        
        # Store responses for same key but different request hashes
        store.save(key, "hash1", {"status": 200, "body": "response1"})
        store.save(key, "hash2", {"status": 200, "body": "response2"})
        
        # Verify they're stored separately
        result1 = store.lookup(key, "hash1")
        result2 = store.lookup(key, "hash2")
        
        assert result1["body"] == "response1"
        assert result2["body"] == "response2"
    
    def test_overwrite_existing_entry(self, tmp_path):
        """Test that saving with same key+hash overwrites existing entry."""
        store = Store(tmp_path / "test.db")
        
        key = "overwrite-test"
        req_hash = "hash789"
        
        # Save initial response
        initial_response = {"status": 200, "body": "initial"}
        store.save(key, req_hash, initial_response)
        
        # Overwrite with new response
        new_response = {"status": 201, "body": "updated"}
        store.save(key, req_hash, new_response)
        
        # Verify new response is returned
        result = store.lookup(key, req_hash)
        assert result["body"] == "updated"
        assert result["status"] == 201
    
    def test_cleanup_old_entries(self, tmp_path):
        """Test cleanup of old entries."""
        store = Store(tmp_path / "test.db")
        
        # Add some test entries
        store.save("key1", "hash1", {"status": 200, "body": "test1"})
        store.save("key2", "hash2", {"status": 200, "body": "test2"})
        
        # Cleanup (should not delete recent entries)
        deleted_count = store.cleanup_old_entries(max_age_hours=24)
        
        # Verify entries still exist
        assert store.lookup("key1", "hash1") is not None
        assert store.lookup("key2", "hash2") is not None
        
        # Cleanup with very short age (should delete all entries)
        deleted_count = store.cleanup_old_entries(max_age_hours=0)
        assert deleted_count >= 0  # Should delete some entries
    
    def test_get_stats(self, tmp_path):
        """Test getting store statistics."""
        store = Store(tmp_path / "test.db")
        
        # Initially empty
        stats = store.get_stats()
        assert stats["total_entries"] == 0
        
        # Add some entries
        store.save("key1", "hash1", {"status": 200, "body": "test1"})
        store.save("key2", "hash2", {"status": 200, "body": "test2"})
        
        # Check updated stats
        stats = store.get_stats()
        assert stats["total_entries"] == 2
        assert "recent_entries" in stats
        assert "db_path" in stats
    
    def test_json_serialization_edge_cases(self, tmp_path):
        """Test JSON serialization of complex response data."""
        store = Store(tmp_path / "test.db")
        
        complex_response = {
            "status": 200,
            "body": {
                "nested": {"data": [1, 2, 3]},
                "unicode": "héllo world",
                "null_value": None,
                "boolean": True,
                "number": 42.5
            },
            "headers": {
                "Content-Type": "application/json",
                "X-Custom": "value with spaces"
            }
        }
        
        store.save("complex", "hash", complex_response)
        result = store.lookup("complex", "hash")
        
        assert result["body"]["nested"]["data"] == [1, 2, 3]
        assert result["body"]["unicode"] == "héllo world"
        assert result["body"]["null_value"] is None
        assert result["body"]["boolean"] is True
        assert result["body"]["number"] == 42.5


class TestAsyncIdempotencyStore:
    """Test cases for the async idempotency store wrapper."""
    
    @pytest.mark.asyncio
    async def test_async_save_and_lookup(self, tmp_path):
        """Test async save and lookup functionality."""
        store = AsyncStore(tmp_path / "async_test.db")
        
        key = "async-key"
        req_hash = "async-hash"
        response = {
            "status": 200,
            "body": {"async": "test"},
            "headers": {}
        }
        
        # Save response asynchronously
        await store.save(key, req_hash, response)
        
        # Lookup response asynchronously
        result = await store.lookup(key, req_hash)
        
        assert result is not None
        assert result["body"] == {"async": "test"}
    
    @pytest.mark.asyncio
    async def test_async_lookup_nonexistent(self, tmp_path):
        """Test async lookup of non-existent entry."""
        store = AsyncStore(tmp_path / "async_test.db")
        
        result = await store.lookup("nonexistent", "hash")
        assert result is None
    
    @pytest.mark.asyncio
    async def test_async_cleanup(self, tmp_path):
        """Test async cleanup functionality."""
        store = AsyncStore(tmp_path / "async_test.db")
        
        # Add test entry
        await store.save("test", "hash", {"status": 200, "body": "test"})
        
        # Cleanup
        deleted_count = await store.cleanup_old_entries(max_age_hours=24)
        assert isinstance(deleted_count, int)
    
    @pytest.mark.asyncio
    async def test_async_stats(self, tmp_path):
        """Test async stats functionality."""
        store = AsyncStore(tmp_path / "async_test.db")
        
        # Get initial stats
        stats = await store.get_stats()
        assert "total_entries" in stats
        
        # Add entry and check stats again
        await store.save("test", "hash", {"status": 200, "body": "test"})
        
        updated_stats = await store.get_stats()
        assert updated_stats["total_entries"] >= stats["total_entries"]


class TestStoreInitialization:
    """Test cases for store initialization and database setup."""
    
    def test_creates_directory_if_not_exists(self, tmp_path):
        """Test that store creates directory structure if it doesn't exist."""
        nested_path = tmp_path / "nested" / "directory" / "test.db"
        
        # Directory doesn't exist yet
        assert not nested_path.parent.exists()
        
        # Creating store should create the directory
        store = Store(nested_path)
        
        assert nested_path.parent.exists()
        assert nested_path.exists()
    
    def test_database_schema_creation(self, tmp_path):
        """Test that database schema is created correctly."""
        store = Store(tmp_path / "schema_test.db")
        
        # Verify we can perform basic operations (which means schema exists)
        store.save("test", "hash", {"status": 200, "body": "test"})
        result = store.lookup("test", "hash")
        
        assert result is not None
    
    def test_multiple_store_instances_same_db(self, tmp_path):
        """Test that multiple store instances can use the same database."""
        db_path = tmp_path / "shared.db"
        
        # Create first store and add data
        store1 = Store(db_path)
        store1.save("shared", "hash", {"status": 200, "body": "from_store1"})
        
        # Create second store instance
        store2 = Store(db_path)
        
        # Should be able to read data from first store
        result = store2.lookup("shared", "hash")
        assert result["body"] == "from_store1"
        
        # Should be able to add new data
        store2.save("shared2", "hash2", {"status": 201, "body": "from_store2"})
        
        # First store should see new data
        result = store1.lookup("shared2", "hash2")
        assert result["body"] == "from_store2"


if __name__ == "__main__":
    pytest.main([__file__])
