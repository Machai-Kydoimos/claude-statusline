#!/usr/bin/env bash
# Check the /sl plugin with one version of Claude Code: its manifests, its tests, and Oxlint
# with that version's types for the plugin API.
#
# usage: tools/check-plugin.sh [oldest | VERSION | latest]
#   oldest   the oldest Claude Code the plugin supports, from plugin.json's engines
#   VERSION  one on npm, such as 2.1.358
#   latest   the newest release (the default)
#
# It needs npm, curl, jq and Bun, and no login. Claude Code goes into a scratch folder, with a
# config folder of its own, so the installed one and its settings are left alone. The types
# stay in mod/.claude-plugin/types, where `bun run lint` and an editor find them.
set -euo pipefail

usage() { sed -n '5,8s/^# \{0,1\}//p' "$0" >&2; exit 2; }
wanted=${1:-latest}
case $wanted in -*) usage ;; esac
[ "$#" -le 1 ] || usage

cd "$(dirname "${BASH_SOURCE[0]}")/.."
if [ "$wanted" = oldest ]; then
  wanted=$(jq -er '.engines["claude-code"] | capture("^>=(?<oldest>[0-9.]+)$").oldest' \
             mod/.claude-plugin/plugin.json) || {
    echo "check-plugin.sh: no >=X.Y.Z for claude-code in plugin.json's engines" >&2; exit 1
  }
fi

scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
export CLAUDE_CONFIG_DIR=$scratch/config DISABLE_AUTOUPDATER=1
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1

# No lockfile: the package's only dependencies are its own builds for each platform, at its
# version. Its claude is run by its path, so that one on PATH can't stand in for it.
npm install --prefix "$scratch" --no-fund --no-audit "@anthropic-ai/claude-code@$wanted"
claude=$scratch/node_modules/.bin/claude
version=$("$claude" --version)
version=${version%% *}
echo "== Claude Code $version: the marketplace and the plugin"
"$claude" plugin validate --strict .
"$claude" plugin validate --strict mod

echo "== Claude Code $version: the plugin's tests"
"$claude" plugin test mod

# Claude Code writes the types itself, but only in an interactive session, so these are the
# same version's from its repository. Were they missing, Oxlint would report that rather than
# pass (.oxlintrc.json).
echo "== Claude Code $version: Oxlint, with its types"
curl --fail --silent --show-error --retry 3 --create-dirs \
  --output mod/.claude-plugin/types/claude-code/index.d.ts \
  "https://raw.githubusercontent.com/anthropics/claude-code/v$version/mods/types/claude-code.d.ts"
bun install --frozen-lockfile
bun run lint
