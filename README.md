# Domains to CIDR

Русская версия: [README_RU.md](README_RU.md)

## Contents
- `*.har`: Chrome DevTools network exports, top level of the project folder. Converted to `urls.txt` and deleted by `run.sh`
- `*.jsonl`: line-per-event request logs, top level of the project folder (for example `avito-search-requests.jsonl`). Only `"request"` events contribute URLs. Converted to `urls.txt` and deleted by `run.sh`, the same as `.har`
- `extract-har.py`: replaces `urls.txt` with every request URL from the top-level `.har` and `.jsonl` files, then deletes each file that was read successfully
- `urls.txt`: input URLs, created from `.har` and `.jsonl` files and removed after `run.sh` uses it (not in git)
- `extract-domains.py`: merges hostnames from `urls.txt` into `domains.txt`, adding both `host` and `www.host`
- `domains.txt`: input hostnames (not in git, generated from `urls.txt` and/or edited by hand)
- `resolve-domains.py`: resolves A and AAAA records into unique IPs
- `aggregate-cidrs.py`: aggregates `ips.txt` into exact CIDR ranges
- `update-networks.py`: maps IPv4 addresses from `ips.txt` to their /16 networks and appends new ones to `networks.txt`
- `generate-happ-routing.py`: turns `networks.txt` into a Happ routing profile and a `happ://routing/onadd/…` deep link
- `run.sh`: starts DNS resolution in the background with `nohup`

## Requirements
- Python 3
- `getent` (normally provided by `libc-bin` on Debian/Ubuntu)
- No third-party Python packages and no `pip` required

## Run
```bash
chmod +x run.sh
./run.sh
```

`run.sh` first runs `extract-har.py`. If there are top-level `.har` or `.jsonl`
files, it replaces `urls.txt` with all their request URLs and deletes each file
that was read. Unreadable files are kept and reported.

Then `run.sh` runs `extract-domains.py`. Its hosts are merged into
`domains.txt` (existing entries are kept, duplicates removed). Lines that are
not http(s) URLs, and IP-address hosts, are skipped with a warning.

After that, `run.sh` deletes `urls.txt`. Do not keep manual changes in
`urls.txt`; they will be removed on the next run.

Note: the resolver overwrites `ips.txt`. Back up manually added IPs first.

## Monitor
```bash
tail -f resolve.log
# or
tail -f nohup.out
```

The resolver uses `getent ahostsv4` and `getent ahostsv6`, with a hard
subprocess timeout for each lookup and one retry. Results are appended to
`ips.txt` as domains finish. Re-running `run.sh` is refused while the recorded
resolver PID is still running.

## Generate CIDRs after resolution finishes
```bash
python3 aggregate-cidrs.py
cat cidrs.txt
```

## Expand networks
`update-networks.py` maps every IPv4 address in `ips.txt` to its containing /16.
`run.sh` runs it automatically after the resolver finishes. You can also run it
by hand after editing `ips.txt`:
```bash
python3 update-networks.py
```
`networks.txt` is append-only. New /16 networks are added after a comment line.
A /16 is skipped only if that exact line is already listed. Existing lines are
never removed, even if their IPs were removed from `ips.txt`. IPv6 and invalid
lines are skipped.

## Push networks to Happ (routing)
`generate-happ-routing.py` reads `networks.txt` and builds a Happ routing profile
that sends those networks **direct** (bypassing the VPN). Everything else is
proxied (`GlobalProxy` is true), and the standard private/reserved ranges are kept
in `DirectIp` so LAN traffic keeps working. Run it by hand or let `run.sh` run it
automatically after `update-networks.py`:
```bash
python3 generate-happ-routing.py
```
It writes these artifacts:
- `happ-sub.txt`: the **subscription file** for GitHub-hosted delivery (routing link only)
- `happ-routing.json`: the routing profile JSON (editable)
- `happ-routing.link`: the `happ://routing/onadd/<base64>` deep link
- `happ-routing.b64`: the raw base64 payload

Deliver the link to Happ in any of these ways:
- **Read from GitHub (recommended, fully automatic).** `happ-sub.txt` is committed
  to this public repo, so Happ can fetch it straight from the raw URL
  `https://raw.githubusercontent.com/bayunderground/domains-to-cidr/main/happ-sub.txt`.
  Add that URL as a subscription in Happ and enable subscription auto-update; each
  commit that changes `happ-sub.txt` is pulled with no taps. The file holds **only**
  the routing link — never VPN server links, since the repo is public.
- Open the link on the device (or scan `happ-routing.link` as a QR code). `onadd`
  adds **and activates** the profile; use `happ://routing/add/…` for add-only.
- Serve the base64 in a subscription HTTP header `routing: happ://routing/onadd/…`
  or as a line in the subscription body. Combined with subscription auto-update
  (`profile-update-interval`), Happ picks up new CIDRs with no taps.

A profile with the same `Name` (`ru-direct` by default) is **updated in place** when
re-imported, so re-running the generator after `networks.txt` grows and re-sending
the link pushes the new networks automatically. See
[Routing](https://www.happ.su/main/dev-docs/routing) and
[App management](https://www.happ.su/main/dev-docs/app-management).

## Output files
- `ips.txt`: unique resolved IPv4 and IPv6 addresses
- `networks.txt`: IPv4 /16 networks, appended by `update-networks.py`
- `cidrs.txt`: exact aggregated CIDR ranges
- `resolve.log`: progress log
- `nohup.out`: process stdout/stderr
- `failed-domains.txt`: domains with no resolved addresses
- `happ-sub.txt`: routing-only subscription file, committed for Happ to read from GitHub
- `happ-routing.json`: Happ routing profile generated from `networks.txt` (local, git-ignored)
- `happ-routing.link`: `happ://routing/onadd/…` deep link for that profile (local, git-ignored)
- `happ-routing.b64`: the link's base64 payload (local, git-ignored)

CIDR aggregation does not include addresses absent from `ips.txt`. DNS results
are a point-in-time snapshot and may change.
