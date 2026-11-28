#!/usr/bin/env bash
set -euo pipefail
umask 077

home_dir=$(realpath -e -- "$HOME")

home_path() {
  local resolved
  resolved=$(realpath -m -- "$1") || return 1
  if [[ $resolved != "$home_dir/"* ]]; then
    printf 'FaceRecall requires paths under your home directory: %s\n' "$2" >&2
    return 1
  fi
  printf '%s\n' "$resolved"
}

bundle=$(home_path "$(dirname -- "${BASH_SOURCE[0]}")" 'deployment bundle')
cd -- "$bundle"
runtime=$(home_path "${FACERECALL_HOME:-"$home_dir/FaceRecallRuntime"}" 'runtime directory')
if [[ -n ${FACERECALL_SEED:-} ]]; then
  FACERECALL_SEED=$(home_path "$FACERECALL_SEED" 'faculty seed')
fi

# Resolve existing symlinks before allowing reads and writes in deployment directories.
for path in "$bundle"/{.venv,vendor,models,src,dist} "$runtime"/{models,data,tmp}; do
  home_path "$path" 'project directory' >/dev/null
  if [[ -d $path ]]; then
    find -H "$path" -type l -print0 | while IFS= read -r -d '' link; do
      home_path "$link" 'project symlink' >/dev/null
    done
  fi
done
for file in requirements.txt seed_gallery.py; do
  home_path "$bundle/$file" 'bundle file' >/dev/null
done

mkdir -p -- "$runtime/models" "$runtime/data" "$runtime/tmp"
export FACERECALL_HOME=$runtime
export TMPDIR=$runtime/tmp TEMP=$runtime/tmp TMP=$runtime/tmp SQLITE_TMPDIR=$runtime/tmp
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
unset PYTHONHOME PYTHONPATH

if [[ $(uname -s) != Linux || $(uname -m) != x86_64 ]]; then
  echo 'This bundle requires x86_64 Linux.' >&2
  exit 1
fi
glibc=$(getconf GNU_LIBC_VERSION 2>/dev/null || true)
if [[ ! $glibc =~ ^glibc\ ([0-9]+)\.([0-9]+) ]] ||
   (( BASH_REMATCH[1] < 2 || (BASH_REMATCH[1] == 2 && BASH_REMATCH[2] < 28) )); then
  echo 'This bundle requires glibc 2.28 or newer. Check: getconf GNU_LIBC_VERSION' >&2
  exit 1
fi

if [[ ! -x .venv/bin/python ]]; then
  if [[ ! -x vendor/python/bin/python3.12 ]]; then
    tar -xzf vendor/python.tar.gz -C vendor
  fi
  vendor/python/bin/python3.12 -m venv --without-pip .venv
fi

if [[ ! -f .venv/.facerecall-deps-ready ]]; then
  .venv/bin/python -m ensurepip
  PIP_CONFIG_FILE=/dev/null .venv/bin/python -m pip --isolated --disable-pip-version-check --no-cache-dir install --no-index --find-links "$bundle/vendor/wheels" -r requirements.txt
  .venv/bin/python -m pip check
  touch .venv/.facerecall-deps-ready
fi

sha256sum --check models/SHA256SUMS
while read -r checksum source; do
  target="$runtime/models/${source##*/}"
  if [[ ! -f $target ]] || ! cmp -s -- "$source" "$target"; then
    pending=$(mktemp -- "$runtime/models/.model-XXXXXX")
    install -m 600 -- "$source" "$pending"
    mv -f -- "$pending" "$target"
  fi
done < models/SHA256SUMS

if [[ -n ${FACERECALL_SEED:-} ]]; then
  if [[ ! -f $FACERECALL_SEED ]]; then
    echo 'The requested faculty seed file does not exist.' >&2
    exit 1
  fi
  if [[ -e $runtime/data/people.sqlite3 ]]; then
    echo 'Using the existing gallery.'
  else
    # Copy via SQLite and publish atomically without replacing a concurrent import.
    .venv/bin/python seed_gallery.py "$FACERECALL_SEED" "$runtime/data/people.sqlite3"
  fi
fi

exec .venv/bin/python -m uvicorn --app-dir src relay.main:app \
  --host "${FACERECALL_HOST:-127.0.0.1}" --port "${FACERECALL_PORT:-8020}"
