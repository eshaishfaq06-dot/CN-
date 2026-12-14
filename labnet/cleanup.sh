#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "Run with: sudo bash labnet/cleanup.sh"
    exit 1
fi

for ns in cn-client cn-server; do
    if ip netns list | grep -qw "$ns"; then
        ip netns del "$ns"
        echo "Removed namespace: $ns"
    else
        echo "Namespace not present: $ns"
    fi
done

echo "Lab network cleanup finished."