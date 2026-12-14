#!/usr/bin/env bash
# Runs the hub's image locked down, as compose.yaml does, and checks a node can say hello.
# Usage: deploy/docker/smoke-test.sh IMAGE
set -euo pipefail

image=$1
name=polter-smoke-$$
locked=(--read-only --cap-drop ALL --security-opt no-new-privileges:true)
# Keys the providers accept at start; nothing here reaches them.
keys=(--env GLADIA_API_KEY=smoke --env ELEVENLABS_API_KEY=smoke)

docker run --rm "${locked[@]}" "${keys[@]}" "$image" config check

docker run --detach --name "$name" --network host "${locked[@]}" "${keys[@]}" "$image" >/dev/null
trap 'docker rm --force "$name" >/dev/null' EXIT
# Not `docker logs | grep --quiet`: grep's early exit fails the pipe under pipefail.
logged() { grep --quiet --fixed-strings "$1" <<<"$(docker logs "$name" 2>&1)"; }
fail() {
    printf 'smoke test: %s; the hub'"'"'s log:\n' "$1" >&2
    docker logs "$name" >&2 2>&1
    exit 1
}
for _ in $(seq 60); do
    logged "nodes connect to" && break
    [[ $(docker inspect --format '{{.State.Running}}' "$name") == true ]] || fail "the hub stopped"
    sleep 1
done
logged "nodes connect to" || fail "the hub didn't start in 60 s"

# A node from the image's own Python: hello, and the hub keeps the connection.
docker run --rm --network host --entrypoint python "$image" -c '
import asyncio
from websockets.asyncio.client import connect

async def hello():
    async with connect("ws://127.0.0.1:8765", subprotocols=["poltergeist.v1"]) as hub:
        await hub.send("{\"type\": \"hello\", \"node\": \"smoke\", \"capabilities\": []}")
        await asyncio.sleep(1)  # a hub that refused would close by now
        await (await hub.ping())  # the pong: the connection is alive

asyncio.run(hello())
'

docker stop --time 5 "$name" >/dev/null
for line in "smoke connected" "smoke disconnected"; do
    logged "$line" || fail "no \"$line\""
done
echo "smoke test: ok"
