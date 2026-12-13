#!/usr/bin/env bash
# A commit goes through only if sync-docs approved exactly the staged changes.
#   gate.sh approve   run by the skill once the docs are staged
#   gate.sh check     PreToolUse hook on Bash, reads the hook input on stdin
set -euo pipefail

repo=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
marker="$(git -C "$repo" rev-parse --absolute-git-dir)/sync-docs-approved"
staged_hash() { git -C "$repo" diff --cached --binary | git -C "$repo" hash-object --stdin; }

case "${1:-}" in
approve)
	staged_hash >"$marker"
	;;
check)
	input=$(cat)
	command=$(jq -r '.tool_input.command // empty' <<<"$input")
	grep -Eq '(^|[;&|(]|[[:space:]])git([[:space:]]+-C[[:space:]]+[^[:space:]]+)?[[:space:]]+commit([[:space:]]|$)' <<<"$command" || exit 0

	# Commits in other repositories aren't ours to gate.
	cwd=$(jq -r '.cwd // "."' <<<"$input")
	[[ "$(git -C "$cwd" rev-parse --show-toplevel 2>/dev/null)" == "$repo" ]] || exit 0

	# Nothing staged: git refuses the commit itself, or it only rewords one.
	[[ -n "$(git -C "$repo" diff --cached --name-only)" ]] || exit 0

	[[ -f "$marker" && "$(<"$marker")" == "$(staged_hash)" ]] && exit 0
	echo "Staged changes aren't approved by sync-docs. Run the sync-docs skill, then commit in a separate command." >&2
	exit 2
	;;
*)
	echo "usage: gate.sh approve|check" >&2
	exit 64
	;;
esac
