#!/bin/sh
# Run after template rendering, as the unprivileged nginx user. Neither
# environment values nor network details belong in container output.
set -eu
umask 077
cd /etc/nginx/conf.d
links=$(ip -o link show)
addresses=$(ip -o addr show)
if ! printf '%s\n%s\n' "$links" "$addresses" | LC_ALL=C awk -f /etc/nginx/policy.awk; then
    echo "25-gate-policy.sh: invalid interfaces or repository policy" >&2
    exit 1
fi
test -s default.conf
nginx -t -q
