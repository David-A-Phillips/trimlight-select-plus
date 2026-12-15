#!/usr/bin/env bash
# Publish the tagged release from an authenticated checkout.
set -euo pipefail
cd "$(dirname "$0")/.."
repo=David-A-Phillips/trimlight-select-plus
version=$(python3 -c 'import json; print(json.load(open("custom_components/trimlight_select_plus/manifest.json"))["version"])')
tag="v$version"
test "$(git rev-parse HEAD)" = "$(git rev-parse "$tag^{commit}")" || { echo "Check out $tag first."; exit 1; }
git diff --exit-code HEAD
if [[ -n "$(git ls-files --others --exclude-standard custom_components/)" ]]; then
    echo "Unexpected files in custom_components. Check the release contents."
    exit 1
fi
python3 -m unittest discover -s tests
python3 tools/package.py
login=$(gh api user --jq .login)
if [[ "$login" != "${repo%/*}" ]]; then
    echo "Select the GitHub account ${repo%/*} first."
    exit 1
fi
if ! gh repo view "$repo" --json url >/dev/null 2>&1; then
    gh repo create "$repo" --public --description "Local Home Assistant integration for Trimlight Select Plus with CSV patterns, animation controls and scenes"
fi
test "$(gh repo view "$repo" --json visibility --jq .visibility)" = PUBLIC
if ! git remote get-url origin >/dev/null 2>&1; then
    if [[ "$(gh config get git_protocol -h github.com)" == ssh ]]; then
        git remote add origin "git@github.com:$repo.git"
    else
        git remote add origin "https://github.com/$repo.git"
    fi
fi
case "$(git remote get-url --push origin)" in
    "git@github.com:$repo.git"|"https://github.com/$repo.git"|"https://github.com/$repo") ;;
    *) echo "Unexpected origin. Stopping."; exit 1 ;;
esac
git -c credential.https://github.com.helper='!gh auth git-credential' push origin HEAD:refs/heads/main "refs/tags/$tag"
gh repo edit "$repo" --add-topic home-assistant --add-topic hacs --add-topic trimlight --add-topic home-assistant-custom-component
if ! gh release view "$tag" --repo "$repo" >/dev/null 2>&1; then
    gh release create "$tag" trimlight-select-plus.zip --repo "$repo" --verify-tag \
        --title "Trimlight Select Plus $version" --notes-file CHANGELOG.md
fi
gh repo view "$repo" --json url,visibility
gh release view "$tag" --repo "$repo" --json url,assets --jq '.url, .assets[].name'
