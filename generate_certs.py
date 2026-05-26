#!/usr/bin/env python3
"""
Generate self-signed TLS certificates for the chat server
"""

import subprocess
import sys
import os


def generate_certificates():
    """Generate self-signed certificate and key"""
    
    print("Generating self-signed TLS certificate...")
    
    # Check if openssl is available
    try:
        subprocess.run(['openssl', 'version'], capture_output=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        print("Error: OpenSSL is not installed or not in PATH")
        print("Please install OpenSSL to generate certificates")
        sys.exit(1)
    
    # Generate private key and certificate
    cmd = [
        'openssl', 'req', '-x509', '-newkey', 'rsa:4096',
        '-keyout', 'key.pem', '-out', 'cert.pem',
        '-days', '365', '-nodes',
        '-subj', '/CN=localhost/O=ChatServer/C=US'
    ]
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        print("ÃƒÂ¢Ã…â€œÃ¢â‚¬Å“ Certificate and key generated successfully!")
        print("  - cert.pem (certificate)")
        print("  - key.pem (private key)")
        print("\nNote: This is a self-signed certificate for development/testing only.")
        print("For production, use a certificate from a trusted CA.")
        
    except subprocess.CalledProcessError as e:
        print(f"Error generating certificates: {e}")
        print(f"Output: {e.stderr}")
        sys.exit(1)


def main():
    # Check if files already exist
    if os.path.exists('cert.pem') or os.path.exists('key.pem'):
        response = input("Certificate files already exist. Overwrite? (y/N): ")
        if response.lower() != 'y':
            print("Cancelled.")
            return
    
    generate_certificates()


if __name__ == '__main__':
    main()
