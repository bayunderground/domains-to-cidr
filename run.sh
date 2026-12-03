#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

MODE=networks
for arg in "$@"; do
    case "$arg" in
        --whitelist)
            MODE=whitelist
            ;;
        -h|--help)
            cat <<'EOF'
Usage: run.sh [--whitelist]

Default: convert top-level .har/.jsonl files, merge their hosts into
domains.txt and resolve it in the background. New /16 networks are appended to
networks.txt, never covering ranges listed in networks_whitelist.txt.

  --whitelist   Same extraction, but for the whitelist: hosts merge into
                domains_whitelist.txt, resolution feeds networks_whitelist.txt,
                and networks.txt is pruned of every range covered by the
                whitelist. Removed/trimmed entries are printed to the terminal.
EOF
            exit 0
            ;;
        *)
            echo "Unknown option: $arg (try: run.sh --help)" >&2
            exit 1
            ;;
    esac
done

command -v python3 >/dev/null 2>&1 || {
    echo "Error: python3 is required." >&2
    exit 1
}
command -v getent >/dev/null 2>&1 || {
    echo "Error: getent is required (usually provided by libc-bin)." >&2
    exit 1
}

chmod +x resolve-domains.py aggregate-cidrs.py extract-domains.py extract-har.py generate-happ-routing.py

if [[ -f resolve.pid ]] && kill -0 "$(cat resolve.pid)" 2>/dev/null; then
    echo "Resolver is already running with PID $(cat resolve.pid)." >&2
    exit 1
fi

python3 extract-har.py
if [[ "$MODE" == "whitelist" ]]; then
    python3 extract-domains.py --whitelist
else
    python3 extract-domains.py
fi
rm -f urls.txt

if [[ "$MODE" == "whitelist" ]]; then
    # Foreground: the removed networks must be printed in this run's output.
    echo $$ > resolve.pid
    trap 'rm -f resolve.pid' EXIT

    python3 -u resolve-domains.py --whitelist
    python3 -u update-networks.py --whitelist
    python3 -u generate-happ-routing.py

    echo "Whitelist updated: networks_whitelist.txt"
    echo "networks.txt was pruned; removed/trimmed entries are printed above."
    echo "happ-sub.txt regenerated from networks.txt."
else
    nohup sh -c 'python3 -u resolve-domains.py && python3 -u update-networks.py && python3 -u generate-happ-routing.py' > nohup.out 2>&1 &
    echo $! > resolve.pid

    echo "Started DNS resolver (PID $(cat resolve.pid))."
    echo "Monitor: tail -f resolve.log"
    echo "Check:   ps -p \"$(cat resolve.pid)\" -o pid,etime,cmd"
    echo "After completion: networks.txt and happ-sub.txt are updated automatically; optional: python3 aggregate-cidrs.py"
fi
