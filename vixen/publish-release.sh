#!/usr/bin/env bash
set -euo pipefail

assets=$(realpath "$1")
tag=${GITHUB_REF_NAME:?}
repo=${GITHUB_REPOSITORY:?}
[[ "$GITHUB_REF_TYPE" == tag ]] || exit 1
scratch=$(mktemp -d)

release_json() {
    gh api --paginate "repos/$repo/releases?per_page=100" |
        jq -cs --arg tag "$tag" '[.[][] | select(.tag_name == $tag)] | if length <= 1 then .[0] else error("duplicate release tag") end'
}

verify_asset() {
    local file=$1 asset=$2 expected actual size
    expected="sha256:$(sha256sum "$file" | cut -d' ' -f1)"
    actual=$(jq -r '.digest' <<< "$asset")
    size=$(stat -c %s "$file")
    if [[ "$actual" != "$expected" || $(jq -r '.size' <<< "$asset") != "$size" ]]; then
        echo "Release asset mismatch: ${file##*/}" >&2
        return 1
    fi
}

release=$(release_json)
if [[ "$release" == null ]]; then
    cat > "$scratch/notes.md" <<EOF
Vixen Windows x64 FFmpeg $VIXEN_FFMPEG_VERSION for Video effect frame extraction.

Download **ffmpeg.exe**, its **corresponding-source archive**, and the **manifest** below. The manifest contains the SHA-256 and size of each payload. The source archive includes the build recipe, input inventory, license texts, and instructions for provisioning the exact publicly available compiler image and rebuilding offline.

Build run: $GITHUB_SERVER_URL/$repo/actions/runs/$GITHUB_RUN_ID
EOF
    gh release create "$tag" --draft --verify-tag --repo "$repo" \
        --title "Vixen FFmpeg $VIXEN_FFMPEG_VERSION (Windows x64)" --notes-file "$scratch/notes.md"
    # Drafts can take a few seconds to appear in the release list.
    for delay in 1 2 4 8 16; do
        release=$(release_json)
        [[ "$release" == null ]] || break
        sleep "$delay"
    done
    if [[ "$release" == null ]]; then
        release=$(release_json)
    fi
    if [[ "$release" == null ]]; then
        echo "Draft release $tag is not visible yet; rerun the publish job" >&2
        exit 1
    fi
fi
release_id=$(jq -er '.id' <<< "$release")
draft=$(jq -r '.draft' <<< "$release")
for name in ffmpeg.exe ffmpeg-win64-corresponding-source.tar.xz ffmpeg-win64-manifest.json; do
    asset=$(jq -c --arg name "$name" '.assets[] | select(.name == $name)' <<< "$release")
    if [[ -z "$asset" ]]; then
        [[ "$draft" == true ]] || { echo "Published release is missing $name" >&2; exit 1; }
        gh release upload "$tag" "$assets/$name" --repo "$repo"
    else
        verify_asset "$assets/$name" "$asset"
    fi
done
release=$(gh api "repos/$repo/releases/$release_id")
jq -e '[.assets[].name] | sort == ["ffmpeg-win64-corresponding-source.tar.xz", "ffmpeg-win64-manifest.json", "ffmpeg.exe"]' <<< "$release" >/dev/null
for file in "$assets"/*; do
    asset=$(jq -ce --arg name "${file##*/}" '.assets[] | select(.name == $name and .state == "uploaded")' <<< "$release")
    verify_asset "$file" "$asset"
done
if [[ "$draft" == true ]]; then
    gh release edit "$tag" --draft=false --repo "$repo"
fi
gh api "repos/$repo/releases/$release_id" --jq '{id, html_url, draft, assets: [.assets[] | {id, name, digest, size, browser_download_url}]}'
