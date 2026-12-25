#!/bin/sh
# Downloads the files of the image model of aria_models/models.yaml that ARIA_IMAGE_MODEL names, and checks each.
# Runs in the container aria-images-models. A file that is there and right is left alone; a stopped download goes on.
set -eu

catalog="${IMAGE_MODELS_FILE:-/models.yaml}"
to="${IMAGE_MODELS_DIR:-/models}"
name="${ARIA_IMAGE_MODEL:-home_image}"

files="$(tr -d '\r' < "$catalog" |
    sed -n "/^  ${name}:\$/,/^  [A-Za-z0-9_.-][A-Za-z0-9_.-]*:\$/p" |
    sed -n 's/^ *- {file: \([A-Za-z0-9._-]*\), sha256: \([0-9a-f]*\), url: "\(https:[^"]*\)"}.*/\1 \2 \3/p')"
if [ -z "$files" ]; then
    echo "$name states no files in the model catalog" >&2
    exit 1
fi

rm -f "$to/ready"  # aria-images starts when this is there

right() { echo "$2  $1" | sha256sum -c -s; }

echo "$files" | while read -r file sum url; do
    if [ -f "$to/$file" ] && right "$to/$file" "$sum"; then
        echo "$file is there"
        continue
    fi
    echo "$file: downloading"
    wget -q -c -O "$to/$file.part" "$url"
    if ! right "$to/$file.part" "$sum"; then
        rm -f "$to/$file.part"
        echo "$file is not the file the catalog names; nothing was kept" >&2
        exit 1
    fi
    mv "$to/$file.part" "$to/$file"
done
touch "$to/ready"
echo "All files of $name are there"