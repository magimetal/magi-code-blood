#!/bin/sh
set -eu

root=$(git rev-parse --show-toplevel)
export BLOOD_CC="${BLOOD_CC:-$root/scripts/openssl-cc}"
rev=$(git -C "$root" rev-parse --verify "${1:-HEAD}^{commit}")
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' 0

# Substitute a local Git source to exercise the same resolver without publishing.
git clone --quiet --local --no-checkout "$root" "$scratch/source"
source_url=$(printf '%s\n' "file://$scratch/source" | sed 's/[\\&|]/\\&/g')
export BLOOD_PKG_ALLOW_LOCAL=1

read_blood_block() {
    awk -v heading="## $1" '
        $0 == heading { section = 1; next }
        /^## / { section = 0 }
        section && /^```blood$/ { block = 1; next }
        block && /^```$/ { exit }
        block { print }
    ' "$2"
}

for package in codex codemode gore; do
    echo "Checking $package from a separate project"
    git -C "$root" show "$rev:packages/$package/README.md" > "$scratch/README.md"
    mkdir "$scratch/$package"
    (
        cd "$scratch/$package"
        read_blood_block Install "$scratch/README.md" > package.blood
        sed -e "s|https://github.com/magimetal/magi-code-blood.git|$source_url|g" \
            -e "s|FULL_COMMIT_SHA|$rev|g" package.blood > manifest.tmp
        mv manifest.tmp package.blood
        read_blood_block Example "$scratch/README.md" > main.blood
        test -s package.blood && test -s main.blood || exit 1
        blood pkg lock
        blood check
        blood run --release
    )
done
