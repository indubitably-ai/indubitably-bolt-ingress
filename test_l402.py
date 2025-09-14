#!/usr/bin/env python3
"""
Simple test script to verify L402 API setup
"""

import asyncio
import sys
import httpx
from pathlib import Path

# Add the Python SDK to path
sys.path.insert(0, str(Path(__file__).parent / "sdk-py" / "src"))

from l402_client import IndubitablyBoltIngress, MockWallet


async def test_direct_api():
    """Test the FastAPI backend directly"""
    print("Testing FastAPI backend directly...")
    
    async with httpx.AsyncClient() as client:
        # Test health endpoint
        response = await client.get("http://localhost:8000/healthz")
        print(f"   Health check: {response.status_code} - {response.json()}")
        
        # Test pricing endpoint
        response = await client.get("http://localhost:8000/.well-known/pricing.json")
        print(f"   Pricing info: {response.status_code}")
        if response.status_code == 200:
            pricing = response.json()
            print(f"   Routes: {len(pricing['routes'])}")
        
        # Test echo endpoint (should work without payment when accessed directly)
        response = await client.get("http://localhost:8000/v1/echo?msg=direct")
        print(f"   Direct echo: {response.status_code}")
        if response.status_code == 200:
            echo_data = response.json()
            print(f"   Message: {echo_data['message']}")


async def test_proxy_402():
    """Test that the proxy returns 402 for paid endpoints"""
    print("\nTesting L402 proxy (should return 402)...")
    
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get("http://localhost:8082/v1/echo?msg=proxy")
            print(f"   Proxy response: {response.status_code}")
            
            if response.status_code == 402:
                print("   Correctly returned 402 Payment Required")
                www_auth = response.headers.get("WWW-Authenticate", "")
                if "L402" in www_auth:
                    print("   L402 challenge found in WWW-Authenticate header")
                    print(f"   Challenge: {www_auth[:100]}...")
                else:
                    print("   No L402 challenge in WWW-Authenticate header")
            else:
                print(f"   Expected 402, got {response.status_code}")
                
        except Exception as e:
            print(f"   Error testing proxy: {e}")


async def test_l402_client():
    """Test the L402 client with mock wallet"""
    print("\nTesting L402 client with mock wallet...")
    
    try:
        wallet = MockWallet(auto_pay=True)
        
        async with IndubitablyBoltIngress("http://localhost:8082", wallet) as client:
            print("   Created L402 client with mock wallet")
            
            # Test echo endpoint
            response = await client.get("/v1/echo?msg=L402%20Test")
            print(f"   Echo response: {response.status_code}")
            
            if response.status_code == 200:
                data = response.json()
                print(f"   Payment successful! Message: {data['message']}")
                print(f"   Request hash: {data['request_hash']}")
            else:
                print(f"   Unexpected status: {response.status_code}")
                
    except Exception as e:
        print(f"   Error with L402 client: {e}")


async def test_idempotency():
    """Test idempotency with the same key"""
    print("\nTesting idempotency...")
    
    try:
        wallet = MockWallet(auto_pay=True)
        
        async with IndubitablyBoltIngress("http://localhost:8082", wallet) as client:
            # Make two requests with the same idempotency key
            headers = {"Idempotency-Key": "test-key-123"}
            
            response1 = await client.get("/v1/echo?msg=idempotent", headers=headers)
            print(f"   First request: {response1.status_code}")
            
            response2 = await client.get("/v1/echo?msg=idempotent", headers=headers)
            print(f"   Second request: {response2.status_code}")
            
            if response1.status_code == 200 and response2.status_code == 200:
                data1 = response1.json()
                data2 = response2.json()
                
                if data1 == data2:
                    print("   Idempotency working - same response returned")
                else:
                    print("   Different responses returned")
            
    except Exception as e:
        print(f"   Error testing idempotency: {e}")


async def main():
    """Run all tests"""
    print("L402 API Test Suite")
    print("=" * 50)
    
    try:
        await test_direct_api()
        await test_proxy_402()
        await test_l402_client()
        await test_idempotency()
        
        print("\nAll tests completed!")
        print("\nNext steps:")
        print("1. Check Docker logs: docker-compose logs -f")
        print("2. Try the Python SDK examples: python sdk-py/examples/basic_usage.py")
        print("3. Explore the API docs: http://localhost:8000/docs")
        
    except KeyboardInterrupt:
        print("\nTests interrupted by user")
    except Exception as e:
        print(f"\nTest suite failed: {e}")
        return 1
    
    return 0


if __name__ == "__main__":
    print("Make sure the development environment is running:")
    print("  cd infra && ./dev-setup.sh")
    print()
    
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
