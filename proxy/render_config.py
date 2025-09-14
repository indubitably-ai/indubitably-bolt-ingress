#!/usr/bin/env python3
"""
Aperture configuration renderer
Generates aperture.conf from pricing.yaml
"""
import yaml
import sys
import os
from pathlib import Path


def load_pricing_config(pricing_file: str) -> dict:
    """Load pricing configuration from YAML file."""
    with open(pricing_file, 'r') as f:
        return yaml.safe_load(f)


def generate_aperture_config(pricing_config: dict, backend_url: str = "http://api:8000") -> str:
    """Generate Aperture configuration from pricing config."""
    
    config_lines = [
        "# Aperture configuration generated from pricing.yaml",
        "",
        "[Application Options]",
        "debuglevel=debug",
        "network=regtest",
        "",
        "[etcd]",
        "host=etcd:2379",
        "",
        "[authenticator]",
        "disable-auth=false",
        "",
        "[challenger]",
        "disable=false",
        "",
        "# Service definitions",
        ""
    ]
    
    # Generate service configurations
    for route_path, route_config in pricing_config.get('routes', {}).items():
        service_name = route_path.replace('/', '_').replace('*', 'wildcard').strip('_')
        
        price_msat = route_config.get('price_msat', 1000)
        ttl_seconds = route_config.get('ttl_seconds', 120)
        method = route_config.get('method', 'GET')
        
        config_lines.extend([
            f"[service.{service_name}]",
            f"address={backend_url}",
            f"protocol=http",
            f"path={route_path}",
            f"method={method}",
            f"price={price_msat}",
            f"ttl={ttl_seconds}s",
            "capabilities=L402",
            ""
        ])
    
    return "\n".join(config_lines)


def generate_services_yaml(pricing_config: dict, backend_url: str = "http://api:8000") -> str:
    """Generate services.yaml for Aperture from pricing config."""
    
    services = []
    
    for route_path, route_config in pricing_config.get('routes', {}).items():
        service_name = route_path.replace('/', '_').replace('*', 'wildcard').strip('_')
        
        price_msat = route_config.get('price_msat', 1000)
        ttl_seconds = route_config.get('ttl_seconds', 120)
        method = route_config.get('method', 'GET')
        description = route_config.get('description', f'Service for {route_path}')
        
        service = {
            'name': service_name,
            'tier': 'premium',
            'backend': {
                'url': backend_url,
                'timeout': '30s'
            },
            'routing': {
                'path': route_path,
                'method': method.upper()
            },
            'pricing': {
                'price_msat': price_msat,
                'ttl': f'{ttl_seconds}s'
            },
            'constraints': {
                'capabilities': ['L402']
            },
            'metadata': {
                'description': description
            }
        }
        
        services.append(service)
    
    config = {
        'version': '1',
        'services': services
    }
    
    return yaml.dump(config, default_flow_style=False, sort_keys=False)


def main():
    """Main function to render configuration files."""
    if len(sys.argv) < 2:
        print("Usage: python render_config.py <pricing.yaml> [backend_url]")
        sys.exit(1)
    
    pricing_file = sys.argv[1]
    backend_url = sys.argv[2] if len(sys.argv) > 2 else "http://api:8000"
    
    if not os.path.exists(pricing_file):
        print(f"Error: Pricing file {pricing_file} not found")
        sys.exit(1)
    
    try:
        # Load pricing configuration
        pricing_config = load_pricing_config(pricing_file)
        
        # Generate Aperture config
        aperture_config = generate_aperture_config(pricing_config, backend_url)
        
        # Write aperture.conf
        aperture_conf_path = Path(pricing_file).parent / "aperture.conf"
        with open(aperture_conf_path, 'w') as f:
            f.write(aperture_config)
        
        print(f"Generated {aperture_conf_path}")
        
        # Generate services.yaml
        services_yaml = generate_services_yaml(pricing_config, backend_url)
        
        # Write services.yaml
        services_yaml_path = Path(pricing_file).parent / "services.yaml"
        with open(services_yaml_path, 'w') as f:
            f.write(services_yaml)
        
        print(f"Generated {services_yaml_path}")
        
        # Also copy to infra/aperture/ for docker-compose
        infra_aperture_dir = Path(pricing_file).parent.parent / "infra" / "aperture"
        infra_aperture_dir.mkdir(parents=True, exist_ok=True)
        
        infra_services_path = infra_aperture_dir / "services.yaml"
        with open(infra_services_path, 'w') as f:
            f.write(services_yaml)
        
        print(f"Copied to {infra_services_path}")
        
    except Exception as e:
        print(f"Error generating configuration: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
