"""
Pricing configuration loader and validator for L402 API
"""
import yaml
from pathlib import Path
from typing import Dict, Any, Optional
from dataclasses import dataclass
from datetime import timedelta


@dataclass
class RoutePrice:
    """Configuration for a single route's pricing."""
    path: str
    price_msat: int
    ttl_seconds: int
    description: str
    method: str = "GET"
    
    def __post_init__(self):
        """Validate the route price configuration."""
        if self.price_msat < 0:
            raise ValueError(f"Price cannot be negative: {self.price_msat}")
        
        if self.ttl_seconds < 1:
            raise ValueError(f"TTL must be at least 1 second: {self.ttl_seconds}")
        
        if self.ttl_seconds > 3600:  # 1 hour max
            raise ValueError(f"TTL cannot exceed 1 hour: {self.ttl_seconds}")
        
        if not self.path.startswith('/'):
            raise ValueError(f"Path must start with '/': {self.path}")


@dataclass 
class PricingConfig:
    """Complete pricing configuration."""
    version: str
    base_url: str
    routes: Dict[str, RoutePrice]
    default_ttl: int = 120
    max_ttl: int = 300
    
    def __post_init__(self):
        """Validate the pricing configuration."""
        if self.default_ttl < 1 or self.default_ttl > self.max_ttl:
            raise ValueError(f"Invalid default TTL: {self.default_ttl}")
        
        if self.max_ttl > 3600:  # 1 hour max
            raise ValueError(f"Max TTL cannot exceed 1 hour: {self.max_ttl}")


class PricingLoader:
    """Loads and validates pricing configuration from YAML files."""
    
    def __init__(self, config_path: Optional[str] = None):
        """
        Initialize the pricing loader.
        
        Args:
            config_path: Path to the pricing YAML file
        """
        self.config_path = Path(config_path) if config_path else None
        self._config: Optional[PricingConfig] = None
    
    def load_from_yaml(self, yaml_path: str) -> PricingConfig:
        """
        Load pricing configuration from a YAML file.
        
        Args:
            yaml_path: Path to the YAML configuration file
            
        Returns:
            Validated pricing configuration
            
        Raises:
            FileNotFoundError: If the YAML file doesn't exist
            ValueError: If the configuration is invalid
            yaml.YAMLError: If the YAML is malformed
        """
        yaml_file = Path(yaml_path)
        if not yaml_file.exists():
            raise FileNotFoundError(f"Pricing config not found: {yaml_path}")
        
        with open(yaml_file, 'r') as f:
            data = yaml.safe_load(f)
        
        return self._parse_config(data)
    
    def load_from_dict(self, config_data: Dict[str, Any]) -> PricingConfig:
        """
        Load pricing configuration from a dictionary.
        
        Args:
            config_data: Dictionary containing pricing configuration
            
        Returns:
            Validated pricing configuration
        """
        return self._parse_config(config_data)
    
    def _parse_config(self, data: Dict[str, Any]) -> PricingConfig:
        """Parse and validate configuration data."""
        if not isinstance(data, dict):
            raise ValueError("Configuration must be a dictionary")
        
        # Extract basic config
        version = data.get('version', '1.0')
        base_url = data.get('base_url', 'http://localhost:8080')
        default_ttl = data.get('default_ttl', 120)
        max_ttl = data.get('max_ttl', 300)
        
        # Parse routes
        routes_data = data.get('routes', {})
        if not isinstance(routes_data, dict):
            raise ValueError("Routes must be a dictionary")
        
        routes = {}
        for path, route_config in routes_data.items():
            if isinstance(route_config, int):
                # Simple format: path -> price_msat
                route = RoutePrice(
                    path=path,
                    price_msat=route_config,
                    ttl_seconds=default_ttl,
                    description=f"API endpoint: {path}"
                )
            elif isinstance(route_config, dict):
                # Full format with all options
                route = RoutePrice(
                    path=path,
                    price_msat=route_config['price_msat'],
                    ttl_seconds=route_config.get('ttl_seconds', default_ttl),
                    description=route_config.get('description', f"API endpoint: {path}"),
                    method=route_config.get('method', 'GET')
                )
            else:
                raise ValueError(f"Invalid route configuration for {path}: {route_config}")
            
            routes[path] = route
        
        config = PricingConfig(
            version=version,
            base_url=base_url,
            routes=routes,
            default_ttl=default_ttl,
            max_ttl=max_ttl
        )
        
        self._config = config
        return config
    
    def get_route_price(self, path: str, method: str = "GET") -> Optional[RoutePrice]:
        """
        Get pricing information for a specific route.
        
        Args:
            path: URL path
            method: HTTP method
            
        Returns:
            Route pricing information or None if not found
        """
        if not self._config:
            return None
        
        # Try exact match first
        if path in self._config.routes:
            route = self._config.routes[path]
            if route.method.upper() == method.upper():
                return route
        
        # Try pattern matching (simple prefix matching for now)
        for route_path, route in self._config.routes.items():
            if path.startswith(route_path.rstrip('*')) and route.method.upper() == method.upper():
                return route
        
        return None
    
    def get_all_routes(self) -> Dict[str, RoutePrice]:
        """Get all configured routes."""
        if not self._config:
            return {}
        return self._config.routes.copy()
    
    def validate_ttl(self, ttl_seconds: int) -> bool:
        """
        Validate that a TTL is within acceptable bounds.
        
        Args:
            ttl_seconds: TTL to validate
            
        Returns:
            True if valid, False otherwise
        """
        if not self._config:
            return 1 <= ttl_seconds <= 300  # Default bounds
        
        return 1 <= ttl_seconds <= self._config.max_ttl
    
    def get_config(self) -> Optional[PricingConfig]:
        """Get the current configuration."""
        return self._config


# Default configuration for testing
DEFAULT_PRICING_CONFIG = {
    'version': '1.0',
    'base_url': 'http://localhost:8080',
    'default_ttl': 120,
    'max_ttl': 300,
    'routes': {
        '/v1/echo': {
            'price_msat': 3000,
            'ttl_seconds': 120,
            'description': 'Echo service - returns your message with timestamp',
            'method': 'GET'
        },
        '/v1/summarize': {
            'price_msat': 5000,
            'ttl_seconds': 120,
            'description': 'Text summarization service',
            'method': 'POST'
        }
    }
}
