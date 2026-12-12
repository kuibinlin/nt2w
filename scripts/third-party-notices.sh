#!/bin/sh
# Third-party notices (spec section 18.5, ADR-0022): every package of the three
# lockfiles with its licence, then the images and model weights.
#
#   scripts/third-party-notices.sh   write THIRD_PARTY_NOTICES.md
#
# Packages and versions come from the lockfiles; licences from the metadata
# each package installed on this machine declares: backend/.venv and asr-env/.venv
# for Python (make install, then `cd asr-env && uv sync --locked`), and pnpm's own
# `licenses list` for the frontend's node_modules. A package the lockfile pins
# for another platform only is not installed here and is listed as such. The
# images' and models' licences are read from docs/dependency-baseline.md, where
# the dependency skill records them.
#
# Not checked in CI, where the asr-env/ environment is not installed. Regenerate the
# notices before a release and after a dependency change
# (docs/release/licence-review.md).
set -eu
# The same sort order and character handling on every machine.
export LC_ALL=C
cd "$(dirname "$0")/.."

notices=THIRD_PARTY_NOTICES.md
work=$(mktemp -d)
sha256() {
  if command -v sha256sum >/dev/null; then sha256sum "$1"; else shasum -a 256 "$1"; fi | cut -d' ' -f1
}
trap 'rm -rf "$work"' EXIT

for environment in backend asr-env; do
  [ -d "$environment/.venv" ] || {
    echo "$environment/.venv is missing: run make install, and cd asr-env && uv sync --locked." >&2
    exit 1
  }
done
[ -d frontend/node_modules ] || {
  echo "frontend/node_modules is missing: run make install." >&2
  exit 1
}

# A Python package's name as the lockfiles and indexes compare it (PEP 503).
normalise='{ name = tolower($1); gsub(/[-_.]+/, "-", name); $1 = name; print }'

# `name<TAB>licence` for every package installed in a Python environment. The
# licence is the SPDX expression the package declares; else its short licence
# field; else its licence classifiers; else the first line of the licence file
# it ships; else "not declared".
python_licences() {
  for metadata in "$1"/.venv/lib/python*/site-packages/*.dist-info/METADATA; do
    licence_file=$(find "$(dirname "$metadata")" -iname 'licen[cs]e*' -type f | sort | head -n 1)
    first_line=""
    [ -n "$licence_file" ] && first_line=$(grep -m 1 '[A-Za-z]' "$licence_file" | sed 's/^[[:blank:]]*//; s/[[:blank:]]*$//')
    awk -v first_line="$first_line" '
      /^$/ { exit }
      /^Name: / { name = substr($0, 7) }
      /^License-Expression: / { expression = substr($0, 21) }
      /^License: / { field = substr($0, 10) }
      /^Classifier: License :: / {
        classifier = substr($0, 24)
        sub(/^OSI Approved :: /, "", classifier)
        classifiers = classifiers (classifiers == "" ? "" : "; ") classifier
      }
      END {
        if (expression != "") licence = expression
        else if (field != "" && length(field) <= 40) licence = field
        else if (classifiers != "") licence = classifiers
        else if (first_line != "") licence = "not declared; its licence file begins \"" first_line "\""
        else licence = "not declared"
        print name "\t" licence
      }
    ' "$metadata"
  done | awk -F '\t' -v OFS='\t' "$normalise"
}

# `name<TAB>version` for every package a uv.lock pins, but the projects themselves.
uv_lock_packages() {
  awk '
    /^\[\[package\]\]/ { name = ""; version = "" }
    /^name = / { name = $3; gsub(/"/, "", name) }
    /^version = / { version = $3; gsub(/"/, "", version) }
    /^source = \{ (editable|virtual|directory) / { name = "" }
    /^source = / && name != "" { print name "\t" version }
  ' "$1" | awk -F '\t' -v OFS='\t' "$normalise"
}

# `name<TAB>version<TAB>licence` for the lockfile's packages named in $2 (one
# per line), with the licences of $3, sorted by name.
python_rows() {
  awk -F '\t' -v OFS='\t' '
    FILENAME == ARGV[1] { wanted[$1] = 1; next }
    FILENAME == ARGV[2] { licence[$1] = $2; next }
    $1 in wanted { print $1, $2, ($1 in licence ? licence[$1] : "not installed on this machine (another platform or build)") }
  ' "$2" "$3" "$1" | sort
}

table() {
  printf '| Package | Version | Licence |\n|---|---|---|\n'
  awk -F '\t' '{ print "| " $1 " | " $2 " | " $3 " |" }'
}

# Python: what each image installs, and what only development needs.
python_licences backend >"$work/backend-licences"
python_licences asr-env >"$work/asr-licences"
cat "$work/backend-licences" "$work/asr-licences" | sort -u -t "$(printf '\t')" -k 1,1 >"$work/python-licences"
uv_lock_packages backend/uv.lock >"$work/backend-lock"
uv_lock_packages asr-env/uv.lock >"$work/asr-lock"
(cd backend && uv export --locked --quiet --no-dev --no-emit-project --no-hashes --format requirements-txt) |
  sed -n 's/^\([A-Za-z0-9][A-Za-z0-9._-]*\)==.*/\1/p' | awk "$normalise" | sort -u >"$work/backend-runtime"
cut -f 1 "$work/backend-lock" | sort -u | comm -23 - "$work/backend-runtime" >"$work/backend-development"
cut -f 1 "$work/asr-lock" | sort -u | comm -23 - "$work/backend-runtime" >"$work/asr-only"
python_rows "$work/backend-lock" "$work/backend-runtime" "$work/python-licences" >"$work/rows-backend"
python_rows "$work/asr-lock" "$work/asr-only" "$work/python-licences" >"$work/rows-asr"
python_rows "$work/backend-lock" "$work/backend-development" "$work/python-licences" >"$work/rows-python-development"

# The frontend: pnpm reads each installed package's package.json.
pnpm_licences() {
  (
    cd frontend
    pnpm="pnpm"
    if command -v fnm >/dev/null; then pnpm="fnm exec --using=.node-version pnpm"; fi
    $pnpm --silent licenses list --json "$@"
  ) | jq -r 'to_entries[].value[] | . as $package | .versions[] | "\($package.name)\t\(.)\t\($package.license)"' | sort -u
}
pnpm_licences --prod >"$work/rows-frontend"
pnpm_licences >"$work/frontend-all"
comm -23 "$work/frontend-all" "$work/rows-frontend" >"$work/rows-frontend-development"
# Packages the lockfile pins that pnpm did not install here: those for other platforms.
# A key is `name@version:`, quoted when the name has a scope (`'@scope/name@version':`).
# The file's first document locks pnpm itself (`packageManager`), the second the frontend.
tr -d "'\"" <frontend/pnpm-lock.yaml | awk '
  /^packages:/ { inside = 1; next }
  /^[a-z]/ { inside = 0 }
  inside && /^  [^ ]/ {
    key = $1; sub(/:$/, "", key)
    at = index(substr(key, 2), "@") + 1
    print substr(key, 1, at - 1) "\t" substr(key, at + 1)
  }
' | sort -u >"$work/frontend-lock"
cut -f 1,2 "$work/frontend-all" | sort -u | comm -23 "$work/frontend-lock" - |
  awk -F '\t' '{ print $1 "\t" $2 "\tnot installed on this machine (another platform)" }' >"$work/rows-frontend-elsewhere"

# The licence (the fourth cell) of the row named $2 in the baseline's section $1.
baseline_licence() {
  awk -F ' \\| ' -v section="## $1" -v name="| $2" '
    /^## / { inside = ($0 == section) }
    inside && $1 == name { print $4; exit }
  ' docs/dependency-baseline.md
}

# The default summary model (ADR-0027, ADR-0028), shown on a line of
# .env.example left commented out (scripts/version-manifest.sh reads it the same way).
summary_model=$(sed -n 's/^# NT2W_SUMMARY_MODEL=//p' .env.example)
[ "$(printf '%s\n' "$summary_model" | grep -c .)" -eq 1 ] || {
  echo ".env.example must name the default summary model on one line: # NT2W_SUMMARY_MODEL=<model>:<tag>" >&2
  exit 1
}

stack_images=$(grep -ho '^ *image: [a-z][^@ ]*@sha256\|^FROM [a-z][^@ ]*@sha256' compose.yaml backend/Dockerfile frontend/Dockerfile backup/Dockerfile |
  sed 's/^ *image: //; s/^FROM //; s/@sha256$//' | sort -u)

counts() {
  cat "$@" | cut -f 3 | sort | uniq -c | sort -rn | awk '{ count = $1; $1 = ""; print "| " substr($0, 2) " | " count " |" }'
}

{
  cat <<EOF
# Third-party notices

NT2W's own code is licensed under the GNU Affero General Public License, version 3 only (\`LICENSE\`, ADR-0022). It uses the components below, each under its own licence. NT2W's repository does not contain their code: the lockfiles name them, and \`make install\` and the image builds fetch them. Their licence texts come with each installed package (Python's \`*.dist-info\`, the frontend's \`node_modules\`).

Generated by \`scripts/third-party-notices.sh\` (\`make third-party-notices\`) from the lockfiles and the licences the installed packages declare; do not edit it by hand. The licence is as each package declares it, not verified against its source. What needs attention for distribution is in \`docs/release/licence-review.md\`. This is not legal advice.

Lockfiles described, by the start of their SHA-256 (in full in \`docs/release/version-manifest.md\`): \`backend/uv.lock\` $(sha256 backend/uv.lock | cut -c 1-12), \`asr-env/uv.lock\` $(sha256 asr-env/uv.lock | cut -c 1-12), \`frontend/pnpm-lock.yaml\` $(sha256 frontend/pnpm-lock.yaml | cut -c 1-12).

## Packages by licence

Shipped in an image (the backend, transcription and frontend images):

| Licence | Packages |
|---|---|
$(counts "$work/rows-backend" "$work/rows-asr" "$work/rows-frontend")

For development, tests and builds only, not shipped:

| Licence | Packages |
|---|---|
$(counts "$work/rows-python-development" "$work/rows-frontend-development")

## Container images

The images the stack runs or is built from, pinned in \`docs/release/version-manifest.md\`. Each also holds its operating system's packages under their own licences; \`make sbom\` lists them per image. Licences as \`docs/dependency-baseline.md\` records them.

| Image | Licence |
|---|---|
$(for image in $stack_images; do
  name=${image%%:*}
  echo "| $image | $(baseline_licence Images "${name##*/}" | grep . || echo "not recorded in the baseline") |"
done)

The transcription image also installs Debian's FFmpeg: $(baseline_licence "Python packages (backend)" FFmpeg).

## Model weights

Downloaded on first use by the operator's instance, never shipped with NT2W.

| Model | Licence |
|---|---|
| Speech recognition and forced alignment: $(awk -F ' \\| ' 'index($1, "| Qwen/") == 1 { sub(/^\| /, "", $1); print $1 " | " $4 }' docs/dependency-baseline.md) |
| The summary model (\`NT2W_SUMMARY_MODEL\`): $summary_model by default (ADR-0027) | $(baseline_licence "Summary model" "$summary_model" | grep . || echo "not recorded in the baseline"); another model under its own licence, which \`ollama show --license <model>\` prints |

## Python packages in the backend image

The backend's runtime packages (\`backend/uv.lock\`, without the development group). The transcription image holds them too.

$(table <"$work/rows-backend")

## Python packages added by the transcription image

Those of \`asr-env/uv.lock\` that the backend image does not hold. PyTorch is pinned three times: the CPU build on Linux, the CUDA build for NVIDIA GPUs (ADR-0026), and the standard build elsewhere. The CUDA build's packages are not installed on this machine; their licences are in the dependency baseline. NVIDIA's libraries: $(baseline_licence "Python packages (transcription worker, \`asr-env/\`)" "NVIDIA CUDA libraries"). Triton: $(baseline_licence "Python packages (transcription worker, \`asr-env/\`)" triton).

$(table <"$work/rows-asr")

## Frontend packages

The frontend's runtime packages (\`pnpm licenses list --prod\`); the image's server holds those of them it uses.

$(table <"$work/rows-frontend")

## Python packages for development only

The backend's development group: tests, lint, types and hooks.

$(table <"$work/rows-python-development")

## Frontend packages for development and builds only

$(table <"$work/rows-frontend-development")

## Packages for other platforms

Pinned by \`frontend/pnpm-lock.yaml\` for operating systems or processors other than the one that generated this file, and pnpm itself, so not installed here and their licences not read. Most are other platforms' builds of a package listed above and share its licence; sharp's libvips builds do not (see the licence review).

$(table <"$work/rows-frontend-elsewhere")
EOF
} >"$notices"

echo "Wrote $notices"
