#!/usr/bin/env python3
"""Map IPv4 addresses from ips.txt to /16 networks and maintain networks.txt.

Each IPv4 address is mapped to its containing /16. Ranges covered by the
whitelist (networks_whitelist.txt) are never written to networks.txt: candidate
networks are split around the whitelist and only the uncovered parts are
appended. networks.txt is append-only otherwise: existing lines are kept,
except that lines intersecting the whitelist are trimmed to their uncovered
remainder or removed entirely. Every such change is printed. IPv6 and invalid
lines are skipped. Addresses in IGNORED (127.0.0.0/16) are never added to
either list and existing entries covering them are removed from networks.txt.

With --whitelist the whitelist is maintained instead of grown: IPv4 addresses
from ips_whitelist.txt are mapped to /16s and appended to networks_whitelist.txt
(same append-only rules), then networks.txt is pruned against the whole
whitelist and each removed or trimmed entry is printed.
"""
from pathlib import Path
import ipaddress
import sys
import time

BASE = Path(__file__).resolve().parent
INPUT = BASE / "ips.txt"
INPUT_WHITELIST = BASE / "ips_whitelist.txt"
OUTPUT = BASE / "networks.txt"
OUTPUT_WHITELIST = BASE / "networks_whitelist.txt"
PREFIX = 16
IGNORED = [ipaddress.IPv4Network("127.0.0.0/16")]


def net_sort_key(network):
    return int(network.network_address), network.prefixlen


def read_network_file(path):
    """Return (ordered unique IPv4 networks, invalid lines, skipped IPv6 lines)."""
    networks = []
    seen = set()
    invalid = []
    skipped_ipv6 = 0

    if not path.exists():
        return networks, invalid, skipped_ipv6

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
            skipped_ipv6 += 1
            continue
        if network in seen:
            continue
        seen.add(network)
        networks.append(network)

    return networks, invalid, skipped_ipv6


def read_blocks(path):
    """Return (/16 blocks covering the IPv4 addresses, invalid lines, IPv6 count)."""
    blocks = set()
    invalid = []
    skipped_ipv6 = 0

    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        value = line.strip()
        if not value or value.startswith("#"):
            continue
        try:
            address = ipaddress.ip_address(value)
        except ValueError:
            invalid.append((line_number, value))
            continue
        if address.version == 6:
            skipped_ipv6 += 1
            continue
        if any(address in network for network in IGNORED):
            continue
        blocks.add(ipaddress.IPv4Network(f"{address}/{PREFIX}", strict=False))

    return blocks, invalid, skipped_ipv6


def subtract(network, exclusions):
    """Return sorted pieces of network not covered by any exclusion.

    CIDR blocks are aligned, so two of them either are disjoint or one contains
    the other; every exclusion therefore removes whole subnets or the whole
    network, never a partial overlap.
    """
    remaining = [network]
    for exclusion in exclusions:
        pieces = []
        for piece in remaining:
            if exclusion.subnet_of(piece):
                pieces.extend(piece.address_exclude(exclusion))
            elif not piece.subnet_of(exclusion):
                pieces.append(piece)
        remaining = pieces
    return sorted(remaining, key=net_sort_key)


def uncovered(blocks, exclusions):
    """Return sorted pieces of the /16 blocks that no exclusion covers."""
    pieces = []
    for block in sorted(blocks, key=net_sort_key):
        pieces.extend(subtract(block, exclusions))
    return pieces


def append_networks(path, networks):
    if not networks:
        return
    needs_newline = path.exists() and path.stat().st_size > 0 and not path.read_bytes().endswith(b"\n")
    with path.open("a", encoding="utf-8") as stream:
        if needs_newline:
            stream.write("\n")
        stream.write(f"# added {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        for network in networks:
            stream.write(f"{network}\n")


def prune(path, whitelist):
    """Trim or remove entries covered by whitelist; return report lines.

    Comment and unparseable lines are kept untouched. The file is rewritten only
    when an entry actually changed.
    """
    if not whitelist or not path.exists():
        return []

    kept = []
    report = []
    changed = False

    for line in path.read_text(encoding="utf-8").splitlines():
        value = line.strip()
        if not value or value.startswith("#"):
            kept.append(line)
            continue
        try:
            network = ipaddress.ip_network(value, strict=False)
        except ValueError:
            kept.append(line)
            continue
        if network.version != 4:
            kept.append(line)
            continue

        covered_by = [entry for entry in whitelist if entry.overlaps(network)]
        if not covered_by:
            kept.append(line)
            continue

        changed = True
        pieces = subtract(network, covered_by)
        covered_text = ", ".join(str(entry) for entry in covered_by)
        if pieces:
            kept.extend(str(piece) for piece in pieces)
            report.append(
                f"Trimmed {network} -> {', '.join(str(piece) for piece in pieces)} "
                f"(excluded: {covered_text})"
            )
        else:
            report.append(f"Removed {network} (excluded: {covered_text})")

    if changed:
        path.write_text("".join(line + "\n" for line in kept), encoding="utf-8")

    return report


def report_invalid(title, invalid):
    if not invalid:
        return
    print(f"\n{title}:", file=sys.stderr)
    for line_number, value in invalid:
        print(f"Line {line_number}: {value}", file=sys.stderr)


def main():
    args = sys.argv[1:]
    if any(arg != "--whitelist" for arg in args):
        raise SystemExit("usage: update-networks.py [--whitelist]")
    whitelist_mode = "--whitelist" in args

    invalid_reports = []

    if whitelist_mode:
        blocks = set()
        ips_invalid = []
        skipped_ipv6 = 0
        if INPUT_WHITELIST.exists():
            blocks, ips_invalid, skipped_ipv6 = read_blocks(INPUT_WHITELIST)
        existing, existing_invalid, _ = read_network_file(OUTPUT_WHITELIST)

        new_networks = uncovered(blocks, existing)
        append_networks(OUTPUT_WHITELIST, new_networks)
        if not OUTPUT_WHITELIST.exists():
            OUTPUT_WHITELIST.write_text("", encoding="utf-8")

        print(f"Existing whitelist entries: {len(existing)}")
        print(f"/{PREFIX} networks from {INPUT_WHITELIST.name}: {len(blocks)}")
        print(f"New whitelist entries appended: {len(new_networks)}")
        print(f"IPv6 skipped: {skipped_ipv6}")
        print(f"Saved: {OUTPUT_WHITELIST}")

        invalid_reports.append((f"Skipped invalid entries in {INPUT_WHITELIST.name}", ips_invalid))
        invalid_reports.append((f"Skipped invalid entries in {OUTPUT_WHITELIST.name}", existing_invalid))
    else:
        if not INPUT.exists():
            raise SystemExit(f"Missing {INPUT.name}.")

        blocks, ips_invalid, skipped_ipv6 = read_blocks(INPUT)
        existing, existing_invalid, _ = read_network_file(OUTPUT)
        whitelist, whitelist_invalid, _ = read_network_file(OUTPUT_WHITELIST)

        new_networks = uncovered(blocks, existing + whitelist)
        append_networks(OUTPUT, new_networks)

        print(f"Existing networks: {len(existing)}")
        print(f"/{PREFIX} networks from {INPUT.name}: {len(blocks)}")
        print(f"New networks appended: {len(new_networks)}")
        print(f"Whitelist entries: {len(whitelist)}")
        print(f"IPv6 skipped: {skipped_ipv6}")
        print(f"Saved: {OUTPUT}")

        invalid_reports.append((f"Skipped invalid entries in {INPUT.name}", ips_invalid))
        invalid_reports.append((f"Skipped invalid entries in {OUTPUT.name}", existing_invalid))
        invalid_reports.append((f"Skipped invalid entries in {OUTPUT_WHITELIST.name}", whitelist_invalid))

    # Enforce the whitelist on networks.txt in both modes, so whitelisted
    # ranges never stay (or reappear) there.
    whitelist, _, _ = read_network_file(OUTPUT_WHITELIST)
    report = prune(OUTPUT, whitelist + IGNORED)
    for line in report:
        print(line)
    print(f"{OUTPUT.name} entries removed or trimmed by whitelist: {len(report)}")

    for title, invalid in invalid_reports:
        report_invalid(title, invalid)


if __name__ == "__main__":
    main()
