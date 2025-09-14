"""
Idempotency store for L402 API
"""
import json
import sqlite3
import asyncio
from pathlib import Path
from typing import Optional, Dict, Any
from datetime import datetime, timedelta


class Store:
    """SQLite-based idempotency store for request deduplication."""
    
    def __init__(self, db_path: str):
        """Initialize the store with a SQLite database path."""
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()
    
    def _init_db(self):
        """Initialize the SQLite database with required tables."""
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS idempotency_store (
                    idempotency_key TEXT NOT NULL,
                    request_hash TEXT NOT NULL,
                    response_blob TEXT NOT NULL,
                    status_code INTEGER NOT NULL,
                    headers TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (idempotency_key, request_hash)
                )
            """)
            
            # Create index for cleanup
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_created_at 
                ON idempotency_store(created_at)
            """)
            
            conn.commit()
    
    def save(self, idempotency_key: str, request_hash: str, response: Dict[str, Any]):
        """
        Save a response for idempotency.
        
        Args:
            idempotency_key: Unique key for the request
            request_hash: Hash of the canonical request
            response: Response data with 'status', 'body', and optional 'headers'
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                INSERT OR REPLACE INTO idempotency_store 
                (idempotency_key, request_hash, response_blob, status_code, headers)
                VALUES (?, ?, ?, ?, ?)
            """, (
                idempotency_key,
                request_hash,
                json.dumps(response.get('body', {})),
                response.get('status', 200),
                json.dumps(response.get('headers', {}))
            ))
            conn.commit()
    
    def lookup(self, idempotency_key: str, request_hash: str) -> Optional[Dict[str, Any]]:
        """
        Look up a cached response.
        
        Args:
            idempotency_key: Unique key for the request
            request_hash: Hash of the canonical request
        
        Returns:
            Cached response data or None if not found
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.execute("""
                SELECT response_blob, status_code, headers, created_at
                FROM idempotency_store
                WHERE idempotency_key = ? AND request_hash = ?
            """, (idempotency_key, request_hash))
            
            row = cursor.fetchone()
            if row:
                return {
                    'body': json.loads(row['response_blob']),
                    'status': row['status_code'],
                    'headers': json.loads(row['headers'] or '{}'),
                    'created_at': row['created_at']
                }
        
        return None
    
    def cleanup_old_entries(self, max_age_hours: int = 24):
        """
        Clean up old idempotency entries.
        
        Args:
            max_age_hours: Maximum age of entries to keep (default: 24 hours)
        """
        cutoff = datetime.now() - timedelta(hours=max_age_hours)
        
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("""
                DELETE FROM idempotency_store
                WHERE created_at < ?
            """, (cutoff.isoformat(),))
            
            deleted_count = cursor.rowcount
            conn.commit()
            
        return deleted_count
    
    def get_stats(self) -> Dict[str, Any]:
        """Get statistics about the idempotency store."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute("SELECT COUNT(*) as total FROM idempotency_store")
            total = cursor.fetchone()[0]
            
            cursor = conn.execute("""
                SELECT COUNT(*) as recent 
                FROM idempotency_store 
                WHERE created_at > datetime('now', '-1 hour')
            """)
            recent = cursor.fetchone()[0]
            
        return {
            'total_entries': total,
            'recent_entries': recent,
            'db_path': str(self.db_path)
        }


class AsyncStore:
    """Async wrapper around the synchronous Store for use with FastAPI."""
    
    def __init__(self, db_path: str):
        self._store = Store(db_path)
        self._executor = None
    
    async def save(self, idempotency_key: str, request_hash: str, response: Dict[str, Any]):
        """Async version of save."""
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(
            self._executor, 
            self._store.save, 
            idempotency_key, 
            request_hash, 
            response
        )
    
    async def lookup(self, idempotency_key: str, request_hash: str) -> Optional[Dict[str, Any]]:
        """Async version of lookup."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            self._executor,
            self._store.lookup,
            idempotency_key,
            request_hash
        )
    
    async def cleanup_old_entries(self, max_age_hours: int = 24) -> int:
        """Async version of cleanup."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(
            self._executor,
            self._store.cleanup_old_entries,
            max_age_hours
        )
    
    async def get_stats(self) -> Dict[str, Any]:
        """Async version of get_stats."""
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(self._executor, self._store.get_stats)
