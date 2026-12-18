#!/usr/bin/env bash
# Build the RT-05 submission zip from a fresh git clone. Builds a file only: it uploads nothing.
#
#   bash FULL_CODE/scripts/r5/make_zip.sh ZIPNAME [REF]      e.g.  make_zip.sh ZE26R13_RT05 main
#
# ZIPNAME is the zip's name without .zip, as the organisers set it (ZE26R13_RT05); REF is the branch, tag or commit
# to package (default: main). The repository is cloned into a temporary folder, REF is checked out, and only
# the tracked files under README.md, submission/, FULL_CODE/ and .gitignore are zipped (git archive), so
# .git/, .github/, data/, .venv/ and every untracked or ignored file stay out. The zip is written to dist/.
set -euo pipefail

NAME="${1:?usage: make_zip.sh ZIPNAME [REF]}"
REF="${2:-main}"
case "$NAME" in *[!A-Za-z0-9_-]*) echo "ZIPNAME may hold only letters, digits, _ and -" >&2; exit 2 ;; esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
OUT_DIR="$ROOT/dist"
ZIP="$OUT_DIR/${NAME}.zip"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

git clone -q --no-hardlinks "$ROOT" "$TMP/clone"
# A branch name resolves to the source repository's branch (origin/REF in the clone); tags and commits as given.
TARGET="$(git -C "$TMP/clone" rev-parse -q --verify "origin/$REF^{commit}" || git -C "$TMP/clone" rev-parse --verify "$REF^{commit}")"
git -C "$TMP/clone" checkout -q --detach "$TARGET"
COMMIT="$(git -C "$TMP/clone" rev-parse HEAD)"

for need in README.md .gitignore submission/R5_predictions.csv submission/R5_emerging_flags.csv \
            submission/detector_cmd.txt FULL_CODE/detect.py; do
  [ -f "$TMP/clone/$need" ] || { echo "missing in $REF: $need" >&2; exit 1; }
done

mkdir -p "$OUT_DIR"
rm -f "$ZIP"
git -C "$TMP/clone" archive --format=zip -o "$ZIP" HEAD -- README.md .gitignore submission FULL_CODE

if unzip -Z1 "$ZIP" | grep -Eq '(^|/)(\.git/|\.github/|data/|\.venv/|__pycache__/|\.r5_workspace/|\.pytest_cache/|\.ruff_cache/)|\.env$|\.sqlite$|\.pyc$'; then
  echo "unexpected folder in the zip" >&2; exit 1
fi
echo "commit:  $COMMIT ($REF)"
echo "zip:     $ZIP"
echo "entries: $(unzip -Z1 "$ZIP" | wc -l | tr -d ' ')   size: $(du -h "$ZIP" | cut -f1)"
echo "top level: $(unzip -Z1 "$ZIP" | cut -d/ -f1 | sort -u | tr '\n' ' ')"
