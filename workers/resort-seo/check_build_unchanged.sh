#!/usr/bin/env bash
# Proves the live tour site is untouched by the resort SEO preview work (offline; no deploy, no network).
#   bash <resort-seo dir>/check_build_unchanged.sh
# Fails unless:
#   1. every change since change_base (site.json) is under resort_path (committed, staged, unstaged or untracked);
#   2. the tour site build (site.json build_cmds, run on clean git archives of HEAD and build_base) produces a
#      byte-identical tree outside workers/ (all files), and an identical deploy asset set (.assetsignore applied);
#   3. no tracked file outside resort_path mentions /resort-day-passes/ newly (sitemaps, HTML, configs).
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(git -C "$HERE" rev-parse --show-toplevel)"
cd "$ROOT"
cfg() { python3 -c "import json,sys; c=json.load(open('$HERE/site.json')); v=c['build_check'][sys.argv[1]]; print('\n'.join(v) if isinstance(v,list) else v)" "$1"; }
CHANGE_BASE="$(cfg change_base)"
BUILD_BASE="$(cfg build_base)"
RESORT_PATH="$(cfg resort_path)"
fail=0
bad() { echo "FAIL: $*"; fail=1; }

# 1. Only the resort-only path changed.
changed="$( { git diff --name-only "$CHANGE_BASE"; git ls-files --others --exclude-standard; } | sort -u | grep -v '^$' || true)"
outside="$(printf '%s\n' "$changed" | grep -v '^$' | grep -v "^$RESORT_PATH" || true)"
if [ -n "$outside" ]; then bad "changes outside $RESORT_PATH since $CHANGE_BASE:"; printf '  %s\n' $outside; fi
echo "1. files changed since ${CHANGE_BASE:0:7}: $(printf '%s\n' "$changed" | grep -c . || true), all under $RESORT_PATH: $([ -z "$outside" ] && echo yes || echo NO)"

# 2. Tour site build output identical (HEAD vs build_base).
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
for side in head base; do
  rev=HEAD; [ "$side" = base ] && rev="$BUILD_BASE"
  mkdir "$tmp/$side"
  git archive "$rev" | tar -x -C "$tmp/$side"
  while IFS= read -r cmd; do
    [ -z "$cmd" ] && continue
    (cd "$tmp/$side" && PYTHONDONTWRITEBYTECODE=1 bash -c "$cmd" >/dev/null) || bad "build command failed ($side): $cmd"
  done < <(cfg build_cmds)
  (cd "$tmp/$side" && find . -path ./workers -prune -o -name __pycache__ -prune -o -type f -print0 | LC_ALL=C sort -z \
    | xargs -0 shasum -a 256) > "$tmp/$side.tree"
  # Deploy asset set: what wrangler would upload (assets dir ".", .assetsignore applied as gitignore rules).
  if [ -f "$tmp/$side/.assetsignore" ]; then
    (cd "$tmp/$side" && git init -q . && cp .assetsignore .git/info/exclude && echo '.git' >> .git/info/exclude \
      && git ls-files -o --exclude-standard -z | LC_ALL=C sort -z | xargs -0 shasum -a 256 && rm -rf .git) > "$tmp/$side.assets"
  else
    : > "$tmp/$side.assets"
  fi
done
ht="$(shasum -a 256 < "$tmp/head.tree" | cut -d' ' -f1)"; bt="$(shasum -a 256 < "$tmp/base.tree" | cut -d' ' -f1)"
ha="$(shasum -a 256 < "$tmp/head.assets" | cut -d' ' -f1)"; ba="$(shasum -a 256 < "$tmp/base.assets" | cut -d' ' -f1)"
echo "2. build tree (excl. workers/) sha256 head=$ht base=$bt ($(wc -l < "$tmp/head.tree" | tr -d ' ') files)"
echo "   deploy asset set sha256  head=$ha base=$ba ($(wc -l < "$tmp/head.assets" | tr -d ' ') files)"
[ "$ht" = "$bt" ] || { bad "tour site build output differs from ${BUILD_BASE:0:7}"; diff "$tmp/base.tree" "$tmp/head.tree" | head -20; }
[ "$ha" = "$ba" ] || { bad "deploy asset set differs from ${BUILD_BASE:0:7}"; diff "$tmp/base.assets" "$tmp/head.assets" | head -20; }
if grep -q "resort-day-passes\|rfad-seo" "$tmp/head.assets"; then bad "resort preview files would be deployed"; fi

# 3. No new /resort-day-passes/ mention outside the resort path.
new_refs="$(git grep -l "resort-day-passes" HEAD -- . ":(exclude)$RESORT_PATH" ":(exclude)workers/" 2>/dev/null | sed 's/^HEAD://' | sort || true)"
old_refs="$(git grep -l "resort-day-passes" "$BUILD_BASE" -- . ":(exclude)workers/" 2>/dev/null | sed "s/^$BUILD_BASE://" | sort || true)"
added="$(comm -23 <(printf '%s\n' "$new_refs") <(printf '%s\n' "$old_refs") | grep -v '^$' || true)"
[ -z "$added" ] || { bad "new /resort-day-passes/ references outside $RESORT_PATH:"; printf '  %s\n' $added; }
echo "3. tracked files outside workers/ mentioning resort-day-passes: head=$(printf '%s\n' "$new_refs" | grep -c . || true) base=$(printf '%s\n' "$old_refs" | grep -c . || true)"

if [ "$fail" -ne 0 ]; then echo "check_build_unchanged: FAILED"; exit 1; fi
echo "check_build_unchanged: PASSED"
