"""
Shared test fixtures and utilities for integration tests
"""
import pytest
import requests
import time
import uuid
import re
from typing import Tuple, Optional
import hashlib
from urllib.parse import urlparse, parse_qsl, urlencode


BASE_URL = "http://localhost:8080"
MOCKWALLET_URL = "http://localhost:8080"


def get_l402_challenge(path: str, method: str = "GET", json: Optional[dict] = None) -> Tuple[str, str]:
    """
    Get L402 challenge (macaroon and invoice) from a protected endpoint.
    
    Args:
        path: API endpoint path
        
    Returns:
        Tuple of (macaroon, invoice)
        
    Raises:
        AssertionError: If the response is not a 402 with proper L402 challenge
    """
    # Request the challenge using the intended method/body so the macaroon binds correctly
    response = requests.request(method.upper(), BASE_URL + path, json=json)
    assert response.status_code == 402, f"Expected 402, got {response.status_code}"
    
    auth_header = response.headers.get("WWW-Authenticate")
    assert auth_header is not None, "Missing WWW-Authenticate header"
    assert auth_header.startswith("L402"), f"Invalid auth header: {auth_header}"
    
    # Parse macaroon and invoice from header
    # Format: L402 macaroon="...", invoice="lnbc1...", price_msat=...
    macaroon_match = re.search(r'macaroon="([^"]*)"', auth_header)
    invoice_match = re.search(r'invoice="([^"]*)"', auth_header)
    
    assert macaroon_match, f"No macaroon found in header: {auth_header}"
    assert invoice_match, f"No invoice found in header: {auth_header}"
    
    return macaroon_match.group(1), invoice_match.group(1)


def compute_canonical_request_hash(method: str, path_with_query: str, body: str = "") -> str:
    """
    Compute the canonical request hash identical to the API logic for tests.
    Format: SHA256( METHOD|PATH|sorted_query|SHA256(body) ).
    """
    parsed = urlparse(path_with_query)
    path_only = parsed.path
    if parsed.query:
        params = parse_qsl(parsed.query, keep_blank_values=True)
        params.sort(key=lambda x: x[0])
        canonical_query = urlencode(params)
    else:
        canonical_query = ""
    body_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()
    canonical_string = f"{method.upper()}|{path_only}|{canonical_query}|{body_hash}"
    return hashlib.sha256(canonical_string.encode("utf-8")).hexdigest()


def pay(invoice: str) -> str:
    """
    Pay an invoice using the mock wallet service.
    
    Args:
        invoice: Lightning invoice to pay
        
    Returns:
        Payment preimage
        
    Raises:
        Exception: If payment fails
    """
    response = requests.get(
        f"{MOCKWALLET_URL}/mockwallet/pay",
        params={"invoice": invoice},
        timeout=10
    )
    
    if response.status_code != 200:
        raise Exception(f"Payment failed: {response.status_code} {response.text}")
    
    return response.text.strip()


def auth_headers(macaroon: str, preimage: str, idempotency_key: Optional[str] = None) -> dict:
    """
    Create authorization headers for L402 requests.
    
    Args:
        macaroon: L402 macaroon
        preimage: Payment preimage
        idempotency_key: Optional idempotency key (generates UUID if None)
        
    Returns:
        Dictionary of headers
    """
    if idempotency_key is None:
        idempotency_key = str(uuid.uuid4())
    
    return {
        "Authorization": f"L402 {macaroon}:{preimage}",
        "Idempotency-Key": idempotency_key
    }


def wait_for_service(url: str, timeout: int = 30, service_name: str = "service") -> bool:
    """
    Wait for a service to become available.
    
    Args:
        url: Service URL to check
        timeout: Maximum time to wait in seconds
        service_name: Name of service for logging
        
    Returns:
        True if service is available, False if timeout
    """
    start_time = time.time()
    
    while time.time() - start_time < timeout:
        try:
            response = requests.get(url, timeout=5)
            if response.status_code < 500:  # Any non-5xx response means service is up
                print(f"{service_name} is available")
                return True
        except requests.exceptions.RequestException:
            pass
        
        time.sleep(1)
    
    print(f"{service_name} not available after {timeout}s")
    return False


@pytest.fixture(scope="session", autouse=True)
def wait_for_services():
    """Wait for all required services to be available before running tests."""
    services = [
        (f"{BASE_URL}/healthz", "API"),
        (f"{BASE_URL}/mockwallet/pay?invoice=ping", "Mock Wallet"),
    ]
    
    for url, name in services:
        if not wait_for_service(url, timeout=60, service_name=name):
            pytest.skip(f"{name} service not available")


@pytest.fixture
def unique_idempotency_key():
    """Generate a unique idempotency key for each test."""
    return str(uuid.uuid4())


@pytest.fixture
def test_message():
    """Generate a unique test message for each test."""
    return f"test_message_{int(time.time() * 1000)}"


class TestHelper:
    """Helper class with common test utilities."""
    
    @staticmethod
    def assert_successful_response(response: requests.Response, expected_status: int = 200):
        """Assert that a response is successful with expected status."""
        assert response.status_code == expected_status, (
            f"Expected {expected_status}, got {response.status_code}: {response.text}"
        )
    
    @staticmethod
    def assert_l402_challenge(response: requests.Response):
        """Assert that a response is a proper L402 challenge."""
        assert response.status_code == 402
        auth_header = response.headers.get("WWW-Authenticate")
        assert auth_header is not None
        assert auth_header.startswith("L402")
        assert "macaroon=" in auth_header
        assert "invoice=" in auth_header
    
    @staticmethod
    def assert_forbidden_response(response: requests.Response):
        """Assert that a response is forbidden (403)."""
        assert response.status_code == 403
    
    @staticmethod
    def extract_request_hash(response: requests.Response) -> Optional[str]:
        """Extract request hash from response headers."""
        return response.headers.get("X-Request-Hash")
    
    @staticmethod
    def make_authenticated_request(
        method: str, 
        path: str, 
        idempotency_key: Optional[str] = None,
        **kwargs
    ) -> requests.Response:
        """
        Make an authenticated request by first getting L402 challenge and paying.
        
        Args:
            method: HTTP method (GET, POST, etc.)
            path: API endpoint path
            idempotency_key: Optional idempotency key
            **kwargs: Additional arguments for requests
            
        Returns:
            Authenticated response
        """
        # Get challenge
        macaroon, invoice = get_l402_challenge(path)
        
        # Pay invoice
        preimage = pay(invoice)
        
        # Make authenticated request
        headers = auth_headers(macaroon, preimage, idempotency_key)
        if 'headers' in kwargs:
            headers.update(kwargs['headers'])
            del kwargs['headers']
        
        return requests.request(method, BASE_URL + path, headers=headers, **kwargs)
