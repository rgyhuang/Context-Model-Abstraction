#!/usr/bin/env bash
# Download and verify the evaluation corpora into data/ (gitignored).
#
# Usage: scripts/get_data.sh [--no-enwik8] [--write-manifest]
#   --no-enwik8       skip enwik8 and enwik7 (same as CTC_SKIP_ENWIK8=1)
#   --write-manifest  check sizes only, then (re)write scripts/data_manifest.sha256
#
# Result:
#   data/calgary/     the 14 standard Calgary files (paper3..paper6 are dropped)
#   data/canterbury/  the 11 Canterbury files
#   data/enwik8/      enwik8 (10^8 bytes) and enwik7 (its first 10^7 bytes)
#
# Idempotent: a corpus whose files all have the published size and the SHA-256
# in the manifest is not downloaded again. Archives are untrusted data: each one
# is downloaded into a fresh empty temporary directory, its member names are
# checked, only the expected members are extracted, and only regular files are
# moved into data/. Works with bash 3.2 (macOS) and needs curl, tar and unzip.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DATA="$ROOT/data"
MANIFEST="$ROOT/scripts/data_manifest.sha256"

CALGARY_URL="https://corpus.canterbury.ac.nz/resources/calgary.tar.gz"
CANTERBURY_URL="https://corpus.canterbury.ac.nz/resources/cantrbry.tar.gz"
ENWIK8_URL="https://mattmahoney.net/dc/enwik8.zip"

# name:size, with the published sizes in bytes.
CALGARY_FILES="bib:111261 book1:768771 book2:610856 geo:102400 news:377109
obj1:21504 obj2:246814 paper1:53161 paper2:82199 pic:513216 progc:39611
progl:71646 progp:49379 trans:93695"
CANTERBURY_FILES="alice29.txt:152089 asyoulik.txt:125179 cp.html:24603
fields.c:11150 grammar.lsp:3721 kennedy.xls:1029744 lcet10.txt:426754
plrabn12.txt:481861 ptt5:513216 sum:38240 xargs.1:4227"
ENWIK8_SIZE=100000000
ENWIK7_SIZE=10000000

SKIP_ENWIK8="${CTC_SKIP_ENWIK8:-0}"
WRITE_MANIFEST=0

log() { echo "get_data.sh: $*"; }
die() {
  echo "get_data.sh: error: $*" >&2
  exit 1
}

usage() { sed -n '2,6p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
  case "$1" in
    --no-enwik8) SKIP_ENWIK8=1 ;;
    --write-manifest) WRITE_MANIFEST=1 ;;
    -h | --help)
      usage
      exit 0
      ;;
    *) die "unknown argument: $1 (see --help)" ;;
  esac
  shift
done
[ "$SKIP_ENWIK8" = 0 ] || [ "$SKIP_ENWIK8" = 1 ] || die "CTC_SKIP_ENWIK8 must be 0 or 1"
if [ "$WRITE_MANIFEST" = 1 ] && [ "$SKIP_ENWIK8" = 1 ]; then
  die "--write-manifest needs every file, so it cannot be combined with --no-enwik8"
fi

for tool in curl tar unzip head awk sort; do
  command -v "$tool" > /dev/null || die "missing required tool: $tool"
done
if command -v shasum > /dev/null; then
  sha256_of() { shasum -a 256 < "$1" | awk '{print $1}'; }
elif command -v sha256sum > /dev/null; then
  sha256_of() { sha256sum < "$1" | awk '{print $1}'; }
else
  die "need shasum or sha256sum"
fi

size_of() { wc -c < "$1" | tr -d ' '; }

# Hash checks use the manifest unless we are about to rewrite it.
USE_MANIFEST=0
if [ "$WRITE_MANIFEST" = 0 ]; then
  if [ -f "$MANIFEST" ]; then
    USE_MANIFEST=1
  else
    log "warning: $MANIFEST not found; checking sizes only"
  fi
fi

# check_file REL SIZE: 0 if ROOT/REL is a regular file with the right size and
# manifest hash; otherwise 1, with the reason in REASON.
REASON=""
check_file() {
  local rel="$1" want_size="$2" path="$ROOT/$1" got want_hash
  if [ -L "$path" ] || [ ! -f "$path" ]; then
    REASON="missing or not a regular file"
    return 1
  fi
  got="$(size_of "$path")"
  if [ "$got" != "$want_size" ]; then
    REASON="size $got, expected $want_size"
    return 1
  fi
  if [ "$USE_MANIFEST" = 1 ]; then
    want_hash="$(awk -v p="$rel" '$2 == p {print $1}' "$MANIFEST")"
    if [ -z "$want_hash" ]; then
      REASON="no entry in $(basename "$MANIFEST")"
      return 1
    fi
    got="$(sha256_of "$path")"
    if [ "$got" != "$want_hash" ]; then
      REASON="sha256 $got, expected $want_hash"
      return 1
    fi
  fi
  REASON=""
  return 0
}

# all_ok SUBDIR "name:size ...": 0 if every file verifies. Logs the reason for
# each file that exists but is wrong, and a count of missing files.
all_ok() {
  local sub="$1" entry rel missing=0 bad=0
  for entry in $2; do
    rel="data/$sub/${entry%%:*}"
    if [ ! -e "$ROOT/$rel" ] && [ ! -L "$ROOT/$rel" ]; then
      missing=$((missing + 1))
    elif ! check_file "$rel" "${entry##*:}"; then
      log "$rel: $REASON"
      bad=$((bad + 1))
    fi
  done
  [ "$missing" = 0 ] || log "$sub: $missing file(s) missing"
  [ "$missing" = 0 ] && [ "$bad" = 0 ]
}

# verify_or_die SUBDIR "name:size ...": fail loudly if any file is wrong.
verify_or_die() {
  local sub="$1" entry
  for entry in $2; do
    check_file "data/$sub/${entry%%:*}" "${entry##*:}" ||
      die "data/$sub/${entry%%:*}: $REASON"
  done
}

WORK="$(mktemp -d "${TMPDIR:-/tmp}/ctc-get-data.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT

# download URL DEST MAXBYTES: HTTPS only, including redirects.
download() {
  log "downloading $1"
  curl -fL --retry 3 --proto '=https' --proto-redir '=https' \
    --max-filesize "$3" -o "$2" "$1"
}

# check_names LISTFILE: refuse absolute member paths and '..' components.
check_names() {
  if grep -Eq '(^/|(^|/)\.\.(/|$))' "$1"; then
    die "archive has a member with an absolute path or '..'; refusing to extract"
  fi
}

# require_member LISTFILE NAME: NAME must be a top-level member, exactly once.
require_member() {
  local n
  n="$(awk -v m="$2" '$0 == m {c++} END {print c + 0}' "$1")"
  [ "$n" = 1 ] || die "archive has $n members named '$2', expected 1"
}

# install_file SRC DEST: move a regular file into place with mode 644.
install_file() {
  [ -f "$1" ] && [ ! -L "$1" ] || die "extracted $(basename "$1") is not a regular file"
  chmod 644 "$1"
  mv -f "$1" "$2.part"
  mv -f "$2.part" "$2"
}

# fetch_tar SUBDIR URL "name:size ...": download a .tar.gz and install the files.
fetch_tar() {
  local sub="$1" url="$2" files="$3" tmp entry names="" extra
  tmp="$(mktemp -d "$WORK/$sub.XXXXXX")"
  download "$url" "$tmp/archive.tar.gz" 16777216
  tar -tzf "$tmp/archive.tar.gz" > "$tmp/members.txt"
  check_names "$tmp/members.txt"
  for entry in $files; do
    require_member "$tmp/members.txt" "${entry%%:*}"
    names="$names ${entry%%:*}"
  done
  extra="$(awk -v keep="$names" 'BEGIN {n = split(keep, k, " "); for (i = 1; i <= n; i++) w[k[i]] = 1}
    !($0 in w) {printf "%s%s", sep, $0; sep = " "}' "$tmp/members.txt")"
  [ -z "$extra" ] || log "$sub: ignoring extra archive members: $extra"
  mkdir "$tmp/x"
  # shellcheck disable=SC2086 # names are fixed, space-free and intentionally split
  tar -xzf "$tmp/archive.tar.gz" -C "$tmp/x" --no-same-owner -- $names
  mkdir -p "$DATA/$sub"
  for entry in $files; do
    install_file "$tmp/x/${entry%%:*}" "$DATA/$sub/${entry%%:*}"
  done
  rm -rf "$tmp"
}

# ensure_tar SUBDIR URL "name:size ...": fetch unless already verified.
ensure_tar() {
  if all_ok "$1" "$3"; then
    log "$1: all files present and verified, skipping download"
  else
    fetch_tar "$1" "$2" "$3"
    verify_or_die "$1" "$3"
    log "$1: installed and verified"
  fi
}

ensure_enwik() {
  local tmp
  if check_file data/enwik8/enwik8 "$ENWIK8_SIZE"; then
    log "enwik8: present and verified, skipping download"
  else
    [ ! -e "$DATA/enwik8/enwik8" ] || log "data/enwik8/enwik8: $REASON"
    tmp="$(mktemp -d "$WORK/enwik8.XXXXXX")"
    download "$ENWIK8_URL" "$tmp/enwik8.zip" 67108864
    unzip -Z1 "$tmp/enwik8.zip" > "$tmp/members.txt"
    check_names "$tmp/members.txt"
    require_member "$tmp/members.txt" enwik8
    mkdir "$tmp/x"
    unzip -q "$tmp/enwik8.zip" enwik8 -d "$tmp/x"
    mkdir -p "$DATA/enwik8"
    install_file "$tmp/x/enwik8" "$DATA/enwik8/enwik8"
    rm -rf "$tmp"
    check_file data/enwik8/enwik8 "$ENWIK8_SIZE" || die "data/enwik8/enwik8: $REASON"
    log "enwik8: installed and verified"
  fi
  if check_file data/enwik8/enwik7 "$ENWIK7_SIZE"; then
    log "enwik7: present and verified"
  else
    log "data/enwik8/enwik7: $REASON; building it from enwik8"
    head -c "$ENWIK7_SIZE" "$DATA/enwik8/enwik8" > "$DATA/enwik8/enwik7.part"
    mv -f "$DATA/enwik8/enwik7.part" "$DATA/enwik8/enwik7"
    check_file data/enwik8/enwik7 "$ENWIK7_SIZE" || die "data/enwik8/enwik7: $REASON"
    log "enwik7: built and verified"
  fi
}

# write_manifest: "<sha256>  <path>" for every file, sorted by path.
write_manifest() {
  local entry rel
  {
    for entry in $CALGARY_FILES; do echo "data/calgary/${entry%%:*}"; done
    for entry in $CANTERBURY_FILES; do echo "data/canterbury/${entry%%:*}"; done
    echo data/enwik8/enwik7
    echo data/enwik8/enwik8
  } | LC_ALL=C sort | while read -r rel; do
    echo "$(sha256_of "$ROOT/$rel")  $rel"
  done > "$MANIFEST.tmp"
  mv -f "$MANIFEST.tmp" "$MANIFEST"
  log "wrote $MANIFEST ($(wc -l < "$MANIFEST" | tr -d ' ') files)"
}

mkdir -p "$DATA"
ensure_tar calgary "$CALGARY_URL" "$CALGARY_FILES"
ensure_tar canterbury "$CANTERBURY_URL" "$CANTERBURY_FILES"
if [ "$SKIP_ENWIK8" = 1 ]; then
  log "enwik8: skipped (--no-enwik8 or CTC_SKIP_ENWIK8=1)"
else
  ensure_enwik
fi
[ "$WRITE_MANIFEST" = 0 ] || write_manifest
if [ "$USE_MANIFEST" = 1 ]; then
  log "done: all files match their sizes and $(basename "$MANIFEST")"
else
  log "done: all files match their published sizes"
fi
