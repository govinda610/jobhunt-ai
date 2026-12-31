#!/bin/sh
# Upload the newest backup snapshot from DEST_DIR to a private Google Drive folder via gws, keeping KEEP snapshots.
# Usage: scripts/backup_drive.sh DEST_DIR [FOLDER_NAME] [KEEP]
# If JH_BACKUP_KEY_FILE is set, encrypts the bundle with AES-256 GPG before upload; an unreadable key file is an error.
set -eu
umask 077

if [ "$#" -lt 1 ] || [ "$#" -gt 3 ]; then
    echo "usage: $0 DEST_DIR [FOLDER_NAME] [KEEP]" >&2
    exit 1
fi
dest_dir=$1
folder_name=${2:-jobhuntai-backups}
keep=${3:-8}

newest=$(ls -1 "$dest_dir"/jh-*.db 2>/dev/null | sort -r | head -n 1 || true)
if [ -z "$newest" ]; then
    echo "backup_drive: no jh-*.db backup in $dest_dir" >&2
    exit 1
fi
stamp=$(basename "$newest" | sed 's/^jh-//; s/\.db$//')

tmp_dir=$(mktemp -d)
trap 'rm -rf "$tmp_dir"' EXIT INT TERM

# Collect every file belonging to the newest snapshot (jh-<stamp>.* and optional bot-<stamp>.*).
files=""
for f in "$dest_dir/jh-$stamp.db" "$dest_dir/jh-$stamp.tar.gz" "$dest_dir/bot-$stamp.sqlite" "$dest_dir/bot-$stamp.tar.gz"; do
    if [ -f "$f" ]; then
        files="$files $(basename "$f")"
    fi
done

archive="$tmp_dir/jobhuntai-$stamp.tar.gz"
# shellcheck disable=SC2086
(cd "$dest_dir" && tar -czf "$archive" $files)
upload_path=$archive
upload_name="jobhuntai-$stamp.tar.gz"
mime="application/gzip"

if [ -n "${JH_BACKUP_KEY_FILE:-}" ]; then
    if [ ! -r "$JH_BACKUP_KEY_FILE" ]; then
        echo "backup_drive: cannot read the key file $JH_BACKUP_KEY_FILE; nothing uploaded unencrypted" >&2
        exit 1
    fi
    gpg --batch --yes --symmetric --cipher-algo AES256 --passphrase-file "$JH_BACKUP_KEY_FILE" \
        -o "$archive.gpg" "$archive"
    upload_path="$archive.gpg"
    upload_name="jobhuntai-$stamp.tar.gz.gpg"
    mime="application/pgp-encrypted"
fi

if [ -n "${JH_SAFE:-}" ]; then  # their Drive is not open to this account: the safe puts it there and tidies up
    PYTHONPATH=$(dirname "$0")/.. python3 -c 'import sys; from jh import safe
print("uploaded:", safe.call(f"backup/{sys.argv[2]}", open(sys.argv[1], "rb"), timeout=1800))' "$upload_path" "$upload_name"
    exit
fi

python3 - "$folder_name" "$upload_path" "$upload_name" "$mime" "$keep" <<'EOF'
import json
import os
import subprocess
import sys

folder_name, upload_path, upload_name, mime, keep = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5])

def gws(*args, cwd=None):
    proc = subprocess.run(["gws", *args], capture_output=True, text=True, cwd=cwd)
    if proc.returncode != 0:
        raise RuntimeError(f"gws {' '.join(args[:3])} failed: {(proc.stderr or proc.stdout).strip()[:400]}")
    out = proc.stdout
    start = out.find("{")
    return json.loads(out[start:]) if start >= 0 else {}

# Find or create the Drive folder.
q = f"name = '{folder_name}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
found = gws("drive", "files", "list", "--params", json.dumps({"q": q, "fields": "files(id,name)", "pageSize": 5}))
files = found.get("files") or []
if files:
    folder_id = files[0]["id"]
else:
    created = gws("drive", "files", "create", "--json", json.dumps({
        "name": folder_name,
        "mimeType": "application/vnd.google-apps.folder",
    }))
    folder_id = created["id"]

meta = {"name": upload_name, "parents": [folder_id]}
uploaded = gws("drive", "files", "create", "--json", json.dumps(meta),
               "--upload", os.path.basename(upload_path), "--upload-content-type", mime,
               cwd=os.path.dirname(upload_path))
print(f"uploaded: {upload_name} (id={uploaded.get('id')}, folder={folder_name})")

# Prune older backups in this folder, keeping the newest `keep`.
list_q = f"'{folder_id}' in parents and name contains 'jobhuntai-' and trashed = false"
existing = gws("drive", "files", "list", "--params", json.dumps({
    "q": list_q,
    "orderBy": "createdTime desc",
    "fields": "files(id,name,createdTime)",
    "pageSize": 100,
}))
for old in (existing.get("files") or [])[keep:]:
    gws("drive", "files", "delete", "--params", json.dumps({"fileId": old["id"]}))
    print(f"pruned: {old.get('name')} (id={old.get('id')})")
EOF
