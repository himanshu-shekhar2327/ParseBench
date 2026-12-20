#!/usr/bin/env bash
# Publish the committed code (HEAD) to a Hugging Face Docker Space.
#
# Usage, from anywhere in the repository, after `hf auth login`:
#   scripts/deploy_huggingface.sh <user>/<space>             create (public) or update the Space
#   scripts/deploy_huggingface.sh <user>/<space> --dry-run   only show what would be uploaded
#
# Only files committed at HEAD are sent (git archive), so .env, data/ and any
# other untracked file stay on this machine. No cloud parser keys are sent:
# the Space runs LiteParse and Docling only, unless you add keys as Space
# secrets yourself (read "Deploy" in README.md first).
# Set HF_CLI to the hf command if it is not on PATH, e.g. HF_CLI=.venv/bin/hf.
set -euo pipefail

space="${1:?usage: $0 <user>/<space> [--dry-run]}"
mode="${2:-}"
hf="${HF_CLI:-hf}"
root="$(git rev-parse --show-toplevel)"
commit="$(git -C "$root" rev-parse --short HEAD)"

if [ -n "$(git -C "$root" status --porcelain --untracked-files=no)" ]; then
    echo "Note: uncommitted changes are NOT deployed; this sends commit $commit." >&2
fi

work="$(mktemp -d)"
if [ "$mode" = "--dry-run" ]; then
    echo "Dry run: the Space files are in $work (delete it when done)."
else
    trap 'rm -rf "$work"' EXIT
fi

git -C "$root" archive HEAD | tar -x -C "$work"

# A Space reads its settings from YAML front matter at the top of README.md.
{
    cat <<'YAML'
---
title: ParseBench
emoji: 📄
colorFrom: indigo
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
short_description: Compare document parsers and see where they disagree
---

YAML
    cat "$work/README.md"
} > "$work/README.space.md"
mv "$work/README.space.md" "$work/README.md"

if [ "$mode" = "--dry-run" ]; then
    (cd "$work" && find . -type f | sort)
    exit 0
fi

"$hf" repos create "$space" --type space --sdk docker --public --exist-ok
# --delete removes Space files that are gone from the repository.
"$hf" upload "$space" "$work" . --repo-type space --delete "*" \
    --commit-message "Deploy ParseBench $commit"
echo "Deployed $commit. Build log and app: https://huggingface.co/spaces/$space"
