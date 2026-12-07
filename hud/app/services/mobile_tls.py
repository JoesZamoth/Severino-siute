"""Certificados locais do Mobile Companion (CA + leaf com SAN do IP da LAN).

Nada é baixado e nada é gravado fora da raiz desta instalação. O CA pode ser
instalado no Android para que o Chrome aceite o PWA e libere Web Speech/PWA.
"""

import ipaddress
import os
from datetime import datetime, timedelta
from pathlib import Path

from ..config import ROOT
from ..isolation import is_local_path

TLS_DIR = ROOT / "state" / "mobile_tls"
CA_KEY = TLS_DIR / "ca.key.pem"
CA_CERT = TLS_DIR / "ca.pem"
SERVER_KEY = TLS_DIR / "server.key.pem"
SERVER_CERT = TLS_DIR / "server.pem"


def paths():
    return {
        "dir": TLS_DIR,
        "ca_key": CA_KEY,
        "ca_cert": CA_CERT,
        "key": SERVER_KEY,
        "cert": SERVER_CERT,
    }


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(path), "wb") as handle:
        handle.write(data)
    try:
        os.chmod(str(path), 0o600)
    except OSError:
        pass


def ensure(config=None):
    """Cria (uma vez) a CA e o certificado com SAN para o IP atual."""
    current = paths()
    if all(item.exists() and item.stat().st_size > 0 for item in (
            CA_KEY, CA_CERT, SERVER_KEY, SERVER_CERT)):
        return current

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    from .mobile_server import local_ip

    now = datetime.utcnow()
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "S.E.V.E.R.I.N.O. HUD LOCAL CA"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "severino-hud-local"),
    ])
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=True, content_commitment=False,
            key_encipherment=False, data_encipherment=False,
            key_agreement=False, key_cert_sign=True, crl_sign=True,
            encipher_only=False, decipher_only=False), critical=True)
        .sign(ca_key, hashes.SHA256())
    )

    server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    san = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    for candidate in (local_ip(), str(config.get("mobile.host", "")) if config else ""):
        try:
            address = ipaddress.ip_address(str(candidate))
        except ValueError:
            continue
        if address not in [entry.value for entry in san if isinstance(entry, x509.IPAddress)]:
            san.append(x509.IPAddress(address))
    server_cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([
            x509.NameAttribute(NameOID.COMMON_NAME, "S.E.V.E.R.I.N.O. Mobile Companion"),
        ]))
        .issuer_name(ca_name)
        .public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1825))
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(ca_key, hashes.SHA256())
    )

    pem_private = serialization.Encoding.PEM
    _write(CA_KEY, ca_key.private_bytes(
        pem_private, serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption()))
    _write(CA_CERT, ca_cert.public_bytes(pem_private))
    _write(SERVER_KEY, server_key.private_bytes(
        pem_private, serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption()))
    _write(SERVER_CERT, server_cert.public_bytes(pem_private))
    return current


def describe(config=None):
    enabled = bool(config.get("mobile.https", True)) if config else True
    return [
        "TLS %s" % ("ON" if enabled else "OFF"),
        "CA %s" % (CA_CERT if CA_CERT.exists() else "A GERAR"),
        "RAIZ %s" % ("LOCAL" if is_local_path(TLS_DIR) else "INVÁLIDA"),
    ]
