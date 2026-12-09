#!/bin/sh
# Known vulnerabilities in the dependencies and images (make scan), or each
# image's bill of materials (make sbom), with Trivy run from its pinned image:
# nothing is installed on this machine (spec sections 17.8 and 18.5).
#
#   scripts/scan.sh scan [IMAGE...]   lockfiles and images; fails on a HIGH or
#                                     CRITICAL vulnerability that has a fix
#   scripts/scan.sh sbom [IMAGE...]   CycloneDX per image into .local/sbom/
#
# The images are the backend and frontend built from this tree, under tags of
# their own so that the tags a running stack uses are left alone, and the
# PostgreSQL and Redis images compose.yaml pins. Images named as arguments are
# added from the local Docker engine: the transcription image and Ollama, which
# the default stack never builds or pulls, are scanned that way by hand.
#
# An exception goes in .trivyignore.yaml, with a statement saying why and an
# `expired_at` date, after which the scan fails on it again.
set -eu

TRIVY_IMAGE="aquasec/trivy:0.77.0@sha256:6c905f47039ccead7e05e9c452b9a880e02d5a410d7eb6b70fa71fd9f7f54a36"
mode="${1:-scan}"
case "$mode" in
scan | sbom) ;;
*)
	echo "Usage: scripts/scan.sh scan|sbom [IMAGE...]" >&2
	exit 2
	;;
esac
[ $# -gt 0 ] && shift

cd "$(dirname "$0")/.."
root="$PWD"
images_dir="$root/.local/scan"
sbom_dir="$root/.local/sbom"
mkdir -p "$root/.local/trivy-cache" "$images_dir" "$sbom_dir"
# The saved images are large: removed however the script ends.
trap 'rm -f "$images_dir"/*.tar' EXIT

# The vulnerability database is downloaded once a day into the cache; the
# repository is read-only to the scanner; it runs as this user.
trivy() {
	docker run --rm --user "$(id -u):$(id -g)" --env HOME=/tmp \
		--volume "$root:/src:ro" \
		--volume "$root/.local/trivy-cache:/cache" \
		--volume "$images_dir:/images:ro" \
		--volume "$sbom_dir:/sbom" \
		"$TRIVY_IMAGE" "$@" --cache-dir /cache --quiet
}

GATE="--scanners vuln --severity HIGH,CRITICAL --ignore-unfixed --exit-code 1 --ignorefile /src/.trivyignore.yaml"

pinned_image() {
	sed -n "s/^ *image: *\($1:[^ ]*\) *$/\1/p" compose.yaml
}

# Save a local image to a file the scanner reads, so that it needs no Docker socket.
save() {
	docker save --output "$images_dir/$1.tar" "$2"
}

docker build --quiet --tag nt2w-backend:scan backend >/dev/null
docker build --quiet --tag nt2w-frontend:scan frontend >/dev/null
save backend nt2w-backend:scan
save frontend nt2w-frontend:scan
saved="backend frontend"
for image in "$@"; do
	name=$(echo "$image" | tr -c 'A-Za-z0-9.\n' '-')
	save "$name" "$image"
	saved="$saved $name"
done
from_registry="$(pinned_image postgres) $(pinned_image redis)"

failed=0
case "$mode" in
scan)
	for project in backend asr frontend; do
		echo "== $project lockfile"
		# shellcheck disable=SC2086 # GATE is a list of options
		trivy fs $GATE --include-dev-deps \
			--skip-dirs '**/node_modules' --skip-dirs '**/.venv' --skip-dirs '**/.next' \
			"/src/$project" || failed=1
	done
	for name in $saved; do
		echo "== image $name"
		# shellcheck disable=SC2086
		trivy image $GATE --input "/images/$name.tar" || failed=1
	done
	for image in $from_registry; do
		echo "== image $image"
		# shellcheck disable=SC2086
		trivy image $GATE --image-src remote "$image" || failed=1
	done
	;;
sbom)
	for name in $saved; do
		trivy image --format cyclonedx --output "/sbom/$name.cdx.json" --input "/images/$name.tar"
	done
	for image in $from_registry; do
		name=$(echo "${image%%@*}" | tr ':' '-')
		trivy image --format cyclonedx --output "/sbom/$name.cdx.json" --image-src remote "$image"
	done
	ls -l "$sbom_dir"
	;;
esac
exit "$failed"
