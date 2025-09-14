"""
Unit tests for pricing configuration loader
"""
import pytest
import yaml
import tempfile
import os
import sys
from pathlib import Path

# Add the api directory to the path so we can import modules
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'api'))

from pricing_loader import PricingLoader, RoutePrice, PricingConfig, DEFAULT_PRICING_CONFIG


class TestRoutePrice:
    """Test cases for RoutePrice validation."""
    
    def test_valid_route_price(self):
        """Test creating a valid route price."""
        route = RoutePrice(
            path="/v1/echo",
            price_msat=1000,
            ttl_seconds=120,
            description="Test endpoint"
        )
        
        assert route.path == "/v1/echo"
        assert route.price_msat == 1000
        assert route.ttl_seconds == 120
        assert route.method == "GET"  # Default
    
    def test_negative_price_rejected(self):
        """Test that negative prices are rejected."""
        with pytest.raises(ValueError, match="Price cannot be negative"):
            RoutePrice(
                path="/v1/test",
                price_msat=-100,
                ttl_seconds=120,
                description="Test"
            )
    
    def test_zero_ttl_rejected(self):
        """Test that zero TTL is rejected."""
        with pytest.raises(ValueError, match="TTL must be at least 1 second"):
            RoutePrice(
                path="/v1/test",
                price_msat=1000,
                ttl_seconds=0,
                description="Test"
            )
    
    def test_excessive_ttl_rejected(self):
        """Test that excessive TTL is rejected."""
        with pytest.raises(ValueError, match="TTL cannot exceed 1 hour"):
            RoutePrice(
                path="/v1/test",
                price_msat=1000,
                ttl_seconds=3601,  # > 1 hour
                description="Test"
            )
    
    def test_path_must_start_with_slash(self):
        """Test that path must start with '/'."""
        with pytest.raises(ValueError, match="Path must start with"):
            RoutePrice(
                path="v1/test",  # Missing leading slash
                price_msat=1000,
                ttl_seconds=120,
                description="Test"
            )
    
    def test_custom_method(self):
        """Test setting custom HTTP method."""
        route = RoutePrice(
            path="/v1/test",
            price_msat=1000,
            ttl_seconds=120,
            description="Test",
            method="POST"
        )
        
        assert route.method == "POST"


class TestPricingConfig:
    """Test cases for PricingConfig validation."""
    
    def test_valid_pricing_config(self):
        """Test creating a valid pricing configuration."""
        routes = {
            "/v1/echo": RoutePrice("/v1/echo", 1000, 120, "Echo")
        }
        
        config = PricingConfig(
            version="1.0",
            base_url="http://localhost:8080",
            routes=routes
        )
        
        assert config.version == "1.0"
        assert config.default_ttl == 120
        assert config.max_ttl == 300
    
    def test_invalid_default_ttl(self):
        """Test that invalid default TTL is rejected."""
        routes = {}
        
        with pytest.raises(ValueError, match="Invalid default TTL"):
            PricingConfig(
                version="1.0",
                base_url="http://localhost:8080",
                routes=routes,
                default_ttl=0  # Invalid
            )
    
    def test_excessive_max_ttl(self):
        """Test that excessive max TTL is rejected."""
        routes = {}
        
        with pytest.raises(ValueError, match="Max TTL cannot exceed 1 hour"):
            PricingConfig(
                version="1.0",
                base_url="http://localhost:8080",
                routes=routes,
                max_ttl=3601  # > 1 hour
            )


class TestPricingLoader:
    """Test cases for PricingLoader functionality."""
    
    def test_load_from_dict_simple_format(self):
        """Test loading configuration from dictionary with simple route format."""
        config_data = {
            "version": "1.0",
            "base_url": "http://localhost:8080",
            "routes": {
                "/v1/echo": 3000,  # Simple format: path -> price
                "/v1/summarize": 5000
            }
        }
        
        loader = PricingLoader()
        config = loader.load_from_dict(config_data)
        
        assert config.version == "1.0"
        assert len(config.routes) == 2
        
        echo_route = config.routes["/v1/echo"]
        assert echo_route.price_msat == 3000
        assert echo_route.ttl_seconds == 120  # Default
        assert echo_route.method == "GET"
    
    def test_load_from_dict_full_format(self):
        """Test loading configuration with full route format."""
        config_data = {
            "version": "1.0",
            "base_url": "http://localhost:8080",
            "default_ttl": 60,
            "max_ttl": 300,
            "routes": {
                "/v1/echo": {
                    "price_msat": 3000,
                    "ttl_seconds": 90,
                    "description": "Echo service",
                    "method": "GET"
                },
                "/v1/summarize": {
                    "price_msat": 5000,
                    "ttl_seconds": 120,
                    "description": "Summarization service",
                    "method": "POST"
                }
            }
        }
        
        loader = PricingLoader()
        config = loader.load_from_dict(config_data)
        
        assert config.default_ttl == 60
        assert config.max_ttl == 300
        
        echo_route = config.routes["/v1/echo"]
        assert echo_route.price_msat == 3000
        assert echo_route.ttl_seconds == 90
        assert echo_route.method == "GET"
        
        summarize_route = config.routes["/v1/summarize"]
        assert summarize_route.method == "POST"
    
    def test_load_from_yaml_file(self, tmp_path):
        """Test loading configuration from YAML file."""
        yaml_content = """
version: "1.0"
base_url: "http://localhost:8080"
default_ttl: 120
routes:
  /v1/echo:
    price_msat: 3000
    ttl_seconds: 120
    description: "Echo service"
  /v1/summarize: 5000
"""
        
        yaml_file = tmp_path / "pricing.yaml"
        yaml_file.write_text(yaml_content)
        
        loader = PricingLoader()
        config = loader.load_from_yaml(str(yaml_file))
        
        assert config.version == "1.0"
        assert len(config.routes) == 2
        assert config.routes["/v1/echo"].price_msat == 3000
        assert config.routes["/v1/summarize"].price_msat == 5000
    
    def test_load_nonexistent_file(self):
        """Test loading from non-existent file raises error."""
        loader = PricingLoader()
        
        with pytest.raises(FileNotFoundError):
            loader.load_from_yaml("/nonexistent/path/pricing.yaml")
    
    def test_invalid_yaml_format(self, tmp_path):
        """Test that invalid YAML format raises error."""
        yaml_file = tmp_path / "invalid.yaml"
        yaml_file.write_text("invalid: yaml: content: [")
        
        loader = PricingLoader()
        
        with pytest.raises(yaml.YAMLError):
            loader.load_from_yaml(str(yaml_file))
    
    def test_invalid_config_structure(self):
        """Test that invalid configuration structure raises error."""
        loader = PricingLoader()
        
        # Non-dictionary config
        with pytest.raises(ValueError, match="Configuration must be a dictionary"):
            loader.load_from_dict("not a dict")
        
        # Invalid routes structure
        with pytest.raises(ValueError, match="Routes must be a dictionary"):
            loader.load_from_dict({"routes": "not a dict"})
    
    def test_get_route_price_exact_match(self):
        """Test getting route price with exact path match."""
        loader = PricingLoader()
        config = loader.load_from_dict(DEFAULT_PRICING_CONFIG)
        
        route = loader.get_route_price("/v1/echo", "GET")
        assert route is not None
        assert route.price_msat == 3000
        
        route = loader.get_route_price("/v1/summarize", "POST")
        assert route is not None
        assert route.price_msat == 5000
    
    def test_get_route_price_no_match(self):
        """Test getting route price for non-existent route."""
        loader = PricingLoader()
        config = loader.load_from_dict(DEFAULT_PRICING_CONFIG)
        
        route = loader.get_route_price("/v1/nonexistent", "GET")
        assert route is None
    
    def test_get_route_price_wrong_method(self):
        """Test getting route price with wrong HTTP method."""
        loader = PricingLoader()
        config = loader.load_from_dict(DEFAULT_PRICING_CONFIG)
        
        # Echo is configured for GET, try POST
        route = loader.get_route_price("/v1/echo", "POST")
        assert route is None
    
    def test_get_all_routes(self):
        """Test getting all configured routes."""
        loader = PricingLoader()
        config = loader.load_from_dict(DEFAULT_PRICING_CONFIG)
        
        all_routes = loader.get_all_routes()
        assert len(all_routes) == 2
        assert "/v1/echo" in all_routes
        assert "/v1/summarize" in all_routes
    
    def test_validate_ttl(self):
        """Test TTL validation."""
        loader = PricingLoader()
        config = loader.load_from_dict(DEFAULT_PRICING_CONFIG)
        
        # Valid TTLs
        assert loader.validate_ttl(1) is True
        assert loader.validate_ttl(120) is True
        assert loader.validate_ttl(300) is True
        
        # Invalid TTLs
        assert loader.validate_ttl(0) is False
        assert loader.validate_ttl(-1) is False
        assert loader.validate_ttl(301) is False  # Exceeds max_ttl
    
    def test_validate_ttl_no_config(self):
        """Test TTL validation without loaded configuration."""
        loader = PricingLoader()
        
        # Should use default bounds
        assert loader.validate_ttl(120) is True
        assert loader.validate_ttl(0) is False
        assert loader.validate_ttl(301) is False
    
    def test_mixed_route_formats(self):
        """Test configuration with mixed simple and full route formats."""
        config_data = {
            "version": "1.0",
            "base_url": "http://localhost:8080",
            "routes": {
                "/v1/simple": 1000,  # Simple format
                "/v1/full": {  # Full format
                    "price_msat": 2000,
                    "ttl_seconds": 180,
                    "description": "Full format route",
                    "method": "POST"
                }
            }
        }
        
        loader = PricingLoader()
        config = loader.load_from_dict(config_data)
        
        simple_route = config.routes["/v1/simple"]
        assert simple_route.price_msat == 1000
        assert simple_route.ttl_seconds == 120  # Default
        assert simple_route.method == "GET"  # Default
        
        full_route = config.routes["/v1/full"]
        assert full_route.price_msat == 2000
        assert full_route.ttl_seconds == 180
        assert full_route.method == "POST"
    
    def test_route_validation_enforced(self):
        """Test that route validation is enforced during loading."""
        config_data = {
            "routes": {
                "/v1/invalid": {
                    "price_msat": -100,  # Invalid negative price
                    "ttl_seconds": 120
                }
            }
        }
        
        loader = PricingLoader()
        
        with pytest.raises(ValueError, match="Price cannot be negative"):
            loader.load_from_dict(config_data)


class TestDefaultPricingConfig:
    """Test cases for the default pricing configuration."""
    
    def test_default_config_valid(self):
        """Test that the default configuration is valid."""
        loader = PricingLoader()
        config = loader.load_from_dict(DEFAULT_PRICING_CONFIG)
        
        assert config.version == "1.0"
        assert len(config.routes) == 2
        assert "/v1/echo" in config.routes
        assert "/v1/summarize" in config.routes
    
    def test_default_config_routes(self):
        """Test the specific routes in default configuration."""
        loader = PricingLoader()
        config = loader.load_from_dict(DEFAULT_PRICING_CONFIG)
        
        echo_route = config.routes["/v1/echo"]
        assert echo_route.price_msat == 3000
        assert echo_route.method == "GET"
        
        summarize_route = config.routes["/v1/summarize"]
        assert summarize_route.price_msat == 5000
        assert summarize_route.method == "POST"


if __name__ == "__main__":
    pytest.main([__file__])
