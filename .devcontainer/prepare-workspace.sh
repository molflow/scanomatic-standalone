#!/usr/bin/env bash
set -euo pipefail

workspace="${1:?Pass the absolute checkout path}"
output="$workspace/.devcontainer/compose.workspace.yml"
project_id="$(printf '%s' "$workspace" | cksum | cut -d ' ' -f1)"

same_path_mount() {
  local path="${1//\'/\'\'}"
  path="${path//\$/\$\$}"
  printf "      - type: bind\n        source: '%s'\n        target: '%s'\n" "$path" "$path"
}

# Keep Git's worktree pointers valid by using the host paths inside the container.
temp_output="$(mktemp "${output}.XXXXXX")"
trap 'rm -f -- "$temp_output"' EXIT
{
  printf 'name: scanomatic-dev-%s\nservices:\n  workspace:\n    volumes:\n' "$project_id"
  same_path_mount "$workspace"
  if [[ -f "$workspace/.git" ]]; then
    git_common_dir="$(git -C "$workspace" rev-parse --path-format=absolute --git-common-dir)"
    same_path_mount "$git_common_dir"
  fi
} > "$temp_output"
mv -- "$temp_output" "$output"
