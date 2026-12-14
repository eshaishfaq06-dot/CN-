
#!/usr/bin/env bash
set -Eeuo pipefail

CLIENT="cn-client"
SERVER="cn-server"
VETH_CLIENT="cn-veth-c"
VETH_SERVER="cn-veth-s"

if [[ $EUID -ne 0 ]]; then
    echo "Run with: sudo bash labnet/setup.sh"
    exit 1
fi

for cmd in ip; do
    command -v "$cmd" >/dev/null || {
        echo "Required command not found: $cmd"
        exit 1
    }
done

if ip netns list | grep -qw "$CLIENT" ||
   ip netns list | grep -qw "$SERVER"; then
    echo "A lab namespace already exists. Run cleanup.sh first."
    exit 1
fi

cleanup_on_error() {
    ip netns del "$CLIENT" 2>/dev/null || true
    ip netns del "$SERVER" 2>/dev/null || true
    ip link del "$VETH_CLIENT" 2>/dev/null || true
}
trap cleanup_on_error ERR

ip netns add "$CLIENT"
ip netns add "$SERVER"

ip link add "$VETH_CLIENT" type veth peer name "$VETH_SERVER"
ip link set "$VETH_CLIENT" netns "$CLIENT"
ip link set "$VETH_SERVER" netns "$SERVER"

ip -n "$CLIENT" link set "$VETH_CLIENT" name eth0
ip -n "$SERVER" link set "$VETH_SERVER" name eth0

ip -n "$CLIENT" addr add 10.20.0.1/24 dev eth0
ip -n "$SERVER" addr add 10.20.0.2/24 dev eth0

ip -n "$CLIENT" link set lo up
ip -n "$SERVER" link set lo up
ip -n "$CLIENT" link set eth0 up
ip -n "$SERVER" link set eth0 up

trap - ERR

echo "Lab network created successfully."
echo "Client: 10.20.0.1"
echo "Server: 10.20.0.2"
