#!/bin/sh
set -eu

root=$(git rev-parse --show-toplevel)
export BLOOD_CC="${BLOOD_CC:-$root/scripts/openssl-cc}"
rev=$(git -C "$root" rev-parse --verify "${1:-HEAD}^{commit}")
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' 0

# Each standalone package has a README and a row in the root package table.
# Compare both lists at the requested commit, not in the working tree.
git -C "$root" show "$rev:README.md" > "$scratch/root.md"
awk -F '`' '
    /^## Reusable Blood packages$/ { section = 1; next }
    /^## / { section = 0 }
    section && /^ *\|/ && !/^\| (Package |--- )/ {
        if ($2 !~ /^[a-z][a-z0-9_]*$/ || index($0, "| [`" $2 "`](packages/" $2 "/README.md) |") != 1) {
            print "Invalid reusable package row: " $0 > "/dev/stderr"
            exit 1
        }
        print $2
    }
' "$scratch/root.md" > "$scratch/packages"
test -s "$scratch/packages" || { echo 'No reusable packages advertised' >&2; exit 1; }
sort "$scratch/packages" > "$scratch/advertised"
git -C "$root" ls-tree -r --name-only "$rev" -- packages |
    awk -F/ 'NF == 3 && $3 == "README.md" { print $2 }' | sort > "$scratch/readmes"
diff -u "$scratch/advertised" "$scratch/readmes"

# Substitute a local Git source to exercise the same resolver without publishing.
git clone --quiet --local --no-checkout "$root" "$scratch/source"
export BLOOD_PKG_ALLOW_LOCAL=1

read_blood_block() {
    awk -v heading="## $1" '
        $0 == heading { section = 1; next }
        /^## / { section = 0 }
        section && /^```blood$/ { block = 1; next }
        block && /^```$/ { closed = 1; exit }
        block { print }
        END {
            if (!closed) {
                print "Missing or unclosed Blood block under " heading > "/dev/stderr"
                exit 1
            }
        }
    ' "$2"
}

# Check the README demo's single direct dependency as one block. A matching
# string elsewhere (including a comment or another Dep) is not a pin.
local_manifest() {
    awk -v pkg="$package" -v url="file://$scratch/source" -v rev="$rev" '
        function expect(line) {
            if ((getline) != 1 || $0 != line) exit 1
        }
        # A multiline string could contain a whole example dependency.
        /"""/ { exit 1 }
        /^[[:space:]]*deps[[:space:]]*:/ {
            if (seen++ || $0 != "    deps: [Dep { name: \"" pkg "\", source: .Git {") exit 1
            print
            expect("        url: \"https://github.com/magimetal/magi-code-blood.git\"")
            expect("        rev: \"FULL_COMMIT_SHA\"")
            expect("        path: \"packages/" pkg "\"")
            path = $0
            if ((getline) != 1 || $1 != "},") exit 1
            print "        url: \"" url "\""
            print "        rev: \"" rev "\""
            print path
        }
        { print }
        END { if (!seen) exit 1 }
    ' "$1" || { echo "Expected pinned Git source for packages/$package" >&2; exit 1; }
}

while read -r package; do
    echo "Checking $package from a separate project"
    git -C "$root" show "$rev:packages/$package/README.md" > "$scratch/README.md"
    git -C "$root" cat-file -e "$rev:packages/$package/LICENSE"
    mkdir "$scratch/demo-$package"
    (
        cd "$scratch/demo-$package"
        read_blood_block Install "$scratch/README.md" > manifest.tmp
        local_manifest manifest.tmp > package.blood
        read_blood_block Example "$scratch/README.md" > main.blood
        test -s package.blood && test -s main.blood || exit 1
        blood pkg lock
        # A compiling example alone need not use the advertised dependency.
        awk -F '"' -v package="$package" -v rev="$rev" '
            /LockedDep {/ { name = commit = path = "" }
            /name:/ { name = $2 }
            /commit:/ { commit = $2 }
            /path:/ { path = $2 }
            name == package && commit == rev && path == "packages/" package { found = 1 }
            END { exit !found }
        ' package.lock || { echo "Expected packages/$package at $rev" >&2; exit 1; }
        blood check
        blood run --release
    ) </dev/null
done < "$scratch/packages"
