"""
Request hashing utilities for L402 API
"""
import hashlib
from typing import Dict, Any
from urllib.parse import urlencode, parse_qsl


def canonical_request_hash(method: str, path: str, query_string: str, body: str = "") -> str:
    """
    Create a canonical hash of the request for idempotency and L402 binding.
    
    Args:
        method: HTTP method (GET, POST, etc.)
        path: URL path
        query_string: Query parameters as string (e.g., "a=1&b=2")
        body: Request body as string
    
    Returns:
        SHA256 hash of the canonical request representation
    """
    # Parse and sort query parameters for canonical ordering
    if query_string:
        # Parse query string into key-value pairs
        params = parse_qsl(query_string, keep_blank_values=True)
        # Sort by key for canonical ordering
        params.sort(key=lambda x: x[0])
        # Rebuild query string
        canonical_query = urlencode(params)
    else:
        canonical_query = ""
    
    # Hash the body
    body_hash = hashlib.sha256(body.encode('utf-8')).hexdigest()
    
    # Create canonical string
    canonical_string = f"{method.upper()}|{path}|{canonical_query}|{body_hash}"
    
    # Return SHA256 hash
    return hashlib.sha256(canonical_string.encode('utf-8')).hexdigest()


def hash_request_from_dict(method: str, path: str, query_params: Dict[str, Any], body: str = "") -> str:
    """
    Create canonical hash from dictionary of query parameters.
    
    Args:
        method: HTTP method
        path: URL path
        query_params: Dictionary of query parameters
        body: Request body as string
    
    Returns:
        SHA256 hash of the canonical request representation
    """
    # Convert dict to sorted query string
    if query_params:
        # Sort by key and convert to query string
        sorted_params = sorted(query_params.items())
        query_string = urlencode(sorted_params)
    else:
        query_string = ""
    
    return canonical_request_hash(method, path, query_string, body)
