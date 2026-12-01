#!/usr/bin/env python3
"""Generate a Happ routing profile that sends the collected networks direct.

Reads IPv4 networks from networks.txt (one CIDR per line, ``#`` comments allowed),
puts them into the profile's ``DirectIp`` list, and writes three artifacts:

- ``happ-routing.json``: the routing profile JSON (readable)
- ``happ-routing.link``: the ``happ://routing/onadd/<base64>`` deep link
- ``happ-routing.b64``:  the raw base64 payload (for an HTTP ``routing`` header)

Everything else is proxied (``GlobalProxy`` is true), so the listed networks are
excluded from the VPN and reached directly.

A Happ profile with the same ``Name`` is overwritten/updated when the link is
imported again, so re-run this after networks.txt changes and re-import (or
re-serve) the link to push the new CIDRs into the app. Reuse of the same name is
what makes repeated updates automatic.

No third-party packages required.
"""
from pathlib import Path
import base64
import ipaddress
import json
import sys
import time

BASE = Path(__file__).resolve().parent
INPUT = BASE / "networks.txt"
JSON_OUT = BASE / "happ-routing.json"
LINK_OUT = BASE / "happ-routing.link"
B64_OUT = BASE / "happ-routing.b64"
SUB_OUT = BASE / "happ-sub.txt"

PROFILE_NAME = "ru-direct"

# Reserved/private ranges that must never be routed through the tunnel. Keeping
# them here means local and LAN traffic keeps working while everything else is
# proxied.
BASE_DIRECT_IP = [
    "10.0.0.0/8",
    "172.16.0.0/12",
    "192.168.0.0/16",
    "169.254.0.0/16",
    "224.0.0.0/4",
    "255.255.255.255",
]


def read_networks(path):
    """Return (unique IPv4 network strings, invalid entries)."""
    if not path.exists():
        raise SystemExit(f"Missing {path.name}.")

    networks = []
    seen = set()
    invalid = []

    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        value = line.strip()
        if not value or value.startswith("#"):
            continue
        try:
            network = ipaddress.ip_network(value, strict=False)
        except ValueError:
            invalid.append((line_number, value))
            continue
        if network.version != 4:
            continue
        if network in seen:
            continue
        seen.add(network)
        networks.append(str(network))

    return networks, invalid


def build_profile(name, direct_ip):
    """Return the Happ routing profile as a dict."""
    return {
        "Name": name,
        "GlobalProxy": True,
        "RouteOrder": "block-proxy-direct",
        "RemoteDNSType": "DoH",
        "RemoteDNSDomain": "https://cloudflare-dns.com/dns-query",
        "RemoteDNSIP": "1.1.1.1",
        "DomesticDNSType": "DoH",
        "DomesticDNSDomain": "https://dns.google/dns-query",
        "DomesticDNSIP": "8.8.8.8",
        "Geoipurl": "https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download/geoip.dat",
        "Geositeurl": "https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download/geosite.dat",
        "LastUpdated": "",
        "DnsHosts": {
            "cloudflare-dns.com": "1.1.1.1",
            "dns.google": "8.8.8.8",
        },
        "DirectSites": [],
        "DirectIp": direct_ip,
        "ProxySites": [],
        "ProxyIp": [],
        "BlockSites": [],
        "BlockIp": [],
        "DomainStrategy": "IPIfNonMatch",
        "FakeDNS": False,
        "UseChunkFiles": True,
    }


def main():
    networks, invalid = read_networks(INPUT)

    direct_ip = BASE_DIRECT_IP + networks
    profile = build_profile(PROFILE_NAME, direct_ip)

    payload = json.dumps(profile, ensure_ascii=False, indent=4).encode("utf-8")
    encoded = base64.b64encode(payload).decode("ascii")
    link = f"happ://routing/onadd/{encoded}"

    JSON_OUT.write_text(payload.decode("utf-8") + "\n", encoding="utf-8")
    LINK_OUT.write_text(link + "\n", encoding="utf-8")
    B64_OUT.write_text(encoded + "\n", encoding="utf-8")

    # Subscription body for GitHub-hosted delivery: only the routing link line.
    # Deliberately routing-only -- this file is meant to be committed to a public
    # repository, so it must never contain VPN server links (those are credentials).
    SUB_OUT.write_text(link + "\n", encoding="utf-8")

    print(f"Profile name: {PROFILE_NAME}")
    print(f"Networks from {INPUT.name}: {len(networks)}")
    print(f"DirectIp entries: {len(direct_ip)} (incl. {len(BASE_DIRECT_IP)} reserved)")
    print(f"Deep link: {LINK_OUT}")
    print(f"Profile JSON: {JSON_OUT}")
    print(f"Base64 payload: {B64_OUT}")
    print(f"GitHub subscription file: {SUB_OUT}")
    print("\nImport by opening the link, scanning it as a QR code, or serving the")
    print("base64 in a subscription `routing` header / body line:")
    print(f"  routing: happ://routing/onadd/{encoded[:44]}...")

    if invalid:
        print("\nSkipped invalid entries:", file=sys.stderr)
        for line_number, value in invalid:
            print(f"Line {line_number}: {value}", file=sys.stderr)


if __name__ == "__main__":
    main()
