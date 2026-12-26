"""One-shot constrained LAN CA. Its signing key is never serialized."""
import json
import datetime as dt
import ipaddress
import os
import ssl
import secrets
import socket
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import ec,rsa
from cryptography.x509.oid import NameOID,ExtendedKeyUsageOID
from private_store import HOME,write,read,protect

def name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,cn)])
def issue(addresses,directory=None):
    paths=[(directory or HOME)/k for k in ('Mobile-CA.crt','server.crt','server.key','host.dat')]
    if any(p.exists() for p in paths):raise ValueError('Certificate already enrolled')
    addresses=[str(ipaddress.IPv4Address(a)) for a in addresses]
    if not addresses or len(addresses)>6:raise ValueError('Select one to six IPv4 endpoints')
    ident=secrets.token_hex(4)
    dns='cbm-'+ident+'.local'
    now=dt.datetime.now(dt.timezone.utc)
    issuer=name('Codex Bridge Mobile '+ident.upper())
    ca=rsa.generate_private_key(public_exponent=65537,key_size=3072)
    server=ec.generate_private_key(ec.SECP256R1())
    permitted=[x509.IPAddress(ipaddress.ip_network(addr+'/32')) for addr in addresses]+[x509.DNSName(dns)]
    def cert(subject,pub,days):
        return (x509.CertificateBuilder().subject_name(subject).issuer_name(issuer).public_key(pub)
                .serial_number(x509.random_serial_number()).not_valid_before(now-dt.timedelta(hours=3))
                .not_valid_after(now+dt.timedelta(days=days))
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(pub),False)
                .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca.public_key()),False))
    root=(cert(issuer,ca.public_key(),400)
          .add_extension(x509.BasicConstraints(ca=True,path_length=0),True)
          .add_extension(x509.KeyUsage(False,False,False,False,False,True,True,False,False),True)
          .add_extension(x509.NameConstraints(permitted_subtrees=permitted,excluded_subtrees=None),True)
          .sign(ca,hashes.SHA256()))
    san=[x509.IPAddress(ipaddress.ip_address(a)) for a in addresses]+[x509.DNSName(dns)]
    leaf=(cert(name(dns),server.public_key(),365)
          .add_extension(x509.BasicConstraints(ca=False,path_length=None),True)
          .add_extension(x509.SubjectAlternativeName(san),False)
          .add_extension(x509.KeyUsage(True,False,False,False,False,False,False,False,False),True)
          .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]),False)
          .sign(ca,hashes.SHA256()))
    del ca
    password=secrets.token_urlsafe(48)
    paths[0].write_bytes(root.public_bytes(serialization.Encoding.DER))
    paths[1].write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    paths[2].write_bytes(server.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,
                                              serialization.BestAvailableEncryption(password.encode('ascii'))))
    config={'pin':leaf.fingerprint(hashes.SHA256()).hex(),'name':dns,'addresses':addresses,'unlock':password,'id':ident}
    if directory is None:write('host.dat',config)
    else:paths[3].write_bytes(protect(json.dumps(config).encode('utf-8'),'host.dat'))
    return ident
def server_context():
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(HOME/'server.crt',HOME/'server.key',read('host.dat')['unlock'])
    return ctx
