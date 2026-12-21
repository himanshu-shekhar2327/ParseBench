#!/usr/bin/env bash
# Publish the committed code (HEAD) to Google Cloud Run, inside the free tier.
#
# Usage, from anywhere in the repository, after `gcloud auth login` and
# `gcloud config set project <project-id>`:
#   bash scripts/deploy_cloudrun.sh             build the image and deploy it (public)
#   bash scripts/deploy_cloudrun.sh --dry-run   only show the files and the commands
#
# Settings that keep it free for a demo:
#   - at most one instance, none while nobody is using it (--min-instances 0)
#   - CPU billed only while a request runs (--cpu-throttling)
#   - only the two newest images are kept in Artifact Registry
# Only files committed at HEAD are sent (git archive), so .env, data/ and any
# other untracked file stay on this machine. No cloud parser keys are sent.
#
# Optional, in your shell before running:
#   PARSEBENCH_PASSWORD   every visitor must enter this password (any user name)
#   PROJECT, REGION, SERVICE, REPOSITORY   override the defaults below
#   GCLOUD                the gcloud command if it is not on PATH
set -euo pipefail

mode="${1:-}"
gcloud="${GCLOUD:-gcloud}"
region="${REGION:-us-central1}"
service="${SERVICE:-parsebench}"
repository="${REPOSITORY:-parsebench}"
root="$(git rev-parse --show-toplevel)"
commit="$(git -C "$root" rev-parse --short HEAD)"

dry=false
[ "$mode" = "--dry-run" ] && dry=true

project="${PROJECT:-}"
if [ -z "$project" ] && ! $dry; then
    project="$("$gcloud" config get-value project 2>/dev/null || true)"
fi
if [ -z "$project" ]; then
    if $dry; then
        project="<your-project-id>"
    else
        echo "No Google Cloud project set. Run: gcloud config set project <project-id>" >&2
        exit 1
    fi
fi

if [ -n "$(git -C "$root" status --porcelain --untracked-files=no)" ]; then
    echo "Note: uncommitted changes are NOT deployed; this sends commit $commit." >&2
fi

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
mkdir "$work/source"
git -C "$root" archive HEAD | tar -x -C "$work/source"
# Upload everything in the archive. Without this file gcloud would apply
# .gitignore, which is already reflected in what git archive wrote.
echo ".gcloudignore" > "$work/source/.gcloudignore"

# Keep the newest two images; older ones are deleted (storage over 0.5 GB is billed).
cat > "$work/cleanup-policy.json" <<'JSON'
[
  {"name": "keep-newest-two", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 2}},
  {"name": "delete-the-rest", "action": {"type": "Delete"}, "condition": {"tagState": "any"}}
]
JSON

image="$region-docker.pkg.dev/$project/$repository/$service:$commit"

if [ -n "${PARSEBENCH_PASSWORD:-}" ]; then
    # In a file, so the password is not visible in the process list or printed.
    # YAML single quotes: a ' inside is written twice.
    q="'"
    (umask 077; printf "PARSEBENCH_PASSWORD: '%s'\n" "${PARSEBENCH_PASSWORD//$q/$q$q}" > "$work/env.yaml")
    env_flags=(--env-vars-file "$work/env.yaml")
else
    env_flags=(--clear-env-vars)
fi

run() {
    printf '+'
    printf ' %q' "$@"
    printf '\n'
    if ! $dry; then "$@"; fi
}

if $dry; then
    echo "Dry run for project $project. Files sent to Cloud Build:"
    (cd "$work/source" && find . -type f ! -name .gcloudignore | sort)
    echo "Commands:"
fi

run "$gcloud" services enable run.googleapis.com cloudbuild.googleapis.com \
    artifactregistry.googleapis.com --project "$project"

if $dry || ! "$gcloud" artifacts repositories describe "$repository" \
        --location "$region" --project "$project" >/dev/null 2>&1; then
    run "$gcloud" artifacts repositories create "$repository" --repository-format docker \
        --location "$region" --project "$project" --description "ParseBench images"
fi
run "$gcloud" artifacts repositories set-cleanup-policies "$repository" --location "$region" \
    --project "$project" --policy "$work/cleanup-policy.json" --no-dry-run \
    || echo "Warning: could not set the image cleanup policy; delete old images by hand." >&2

# The first build installs PyTorch, Docling and LibreOffice and downloads the
# models into the image: allow up to an hour.
run "$gcloud" builds submit "$work/source" --tag "$image" --timeout 3600s --project "$project"

run "$gcloud" run deploy "$service" --image "$image" --region "$region" --project "$project" \
    --allow-unauthenticated --min-instances 0 --max-instances 1 --cpu-throttling \
    --cpu 2 --memory 4Gi --timeout 900 --cpu-boost --execution-environment gen2 \
    "${env_flags[@]}"

if ! $dry; then
    url="$("$gcloud" run services describe "$service" --region "$region" --project "$project" \
        --format 'value(status.url)')"
    echo "Deployed $commit: $url"
fi
