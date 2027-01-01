#!/bin/bash
# Build dist/pdf_plan_placer.zip from the last commit.
# The plugin site demands a contact email. It goes into the zip only, never into git.
set -euo pipefail
email=${1:?Give the contact email}
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
git archive HEAD pdf_plan_placer | tar -x -C "$work"
EMAIL="$email" perl -pi -e 's/^email=.*/email=$ENV{EMAIL}/' "$work/pdf_plan_placer/metadata.txt"
mkdir -p dist
rm -f dist/pdf_plan_placer.zip
(cd "$work" && zip -qr - pdf_plan_placer) > dist/pdf_plan_placer.zip
unzip -l dist/pdf_plan_placer.zip
