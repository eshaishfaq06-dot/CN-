#!/usr/bin/env bash
set -Eeuo pipefail

CLIENT="cn-client"
SERVER="cn-server"

if [[ $EUID -ne 0 ]]; then
    echo "Run with: sudo bash labnet/apply_netem.sh [delay_ms] [loss_percent]"
    exit 1
fi

DELAY="${1:-50}"
LOSS="${2:-0}"

if ! [[ "$DELAY" =~ ^[0-9]+$ ]]; then
    echo "Delay must be a non-negative integer."
    exit 1
fi

if ! [[ "$LOSS" =~ ^([0-9]+)(\.[0-9]+)?$ ]] ||
   ! awk -v loss="$LOSS" 'BEGIN { exit !(loss >= 0 && loss <= 100) }'; then
    echo "Loss must be between 0 and 100 percent."
    exit 1
fi

for ns in "$CLIENT" "$SERVER"; do
    if ! ip netns list | grep -qw "$ns"; then
        echo "Namespace $ns not found. Run setup.sh first."
        exit 1
    fi
done

ip netns exec "$CLIENT" tc qdisc replace dev eth0 root netem \
    delay "${DELAY}ms" loss "${LOSS}%"

ip netns exec "$SERVER" tc qdisc replace dev eth0 root netem \
    delay "${DELAY}ms" loss "${LOSS}%"

echo "Network emulation applied."
echo "Delay: ${DELAY} ms"
echo "Packet loss: ${LOSS}%"