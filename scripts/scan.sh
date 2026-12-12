#!/bin/sh
# Known vulnerabilities in the dependencies and images (make scan), or each
# image's bill of materials (make sbom), with Trivy run from its pinned image:
# nothing is installed on this machine (spec sections 17.8 and 18.5).
#
#   scripts/scan.sh scan [IMAGE...]   lockfiles and images; fails on a HIGH or
#                                     CRITICAL vulnerability that has a fix,
#                                     and on any CRITICAL one
#   scripts/scan.sh sbom [IMAGE...]   CycloneDX per image into .local/sbom/
#
# The images are the backend and frontend built from this tree, under tags of
# their own so that the tags a running stack uses are left alone, and the
# PostgreSQL and Redis images compose.yaml pins. Images named as arguments are
# added from the local Docker engine: the transcription image
# (nt2w-transcription:local, or nt2w-transcription-cuda:local for the NVIDIA
# build) and Ollama, which the default stack never builds or pulls, are scanned
# that way by hand. NVIDIA's own advisories, for the driver and the CUDA
# libraries, are published as NVIDIA security bulletins, not to Trivy.
#
# The scanner is a third party's program, so it sees as little as possible: it
# downloads its vulnerability database with nothing else mounted, then scans
# with no network, reading copies of the lockfiles and saved images only. The
# repository, and the .env in it, are never mounted.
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
cache_dir="$PWD/.local/trivy-cache"
inputs_dir="$PWD/.local/scan"
sbom_dir="$PWD/.local/sbom"
rm -rf "$inputs_dir"
mkdir -p "$cache_dir" "$inputs_dir" "$sbom_dir"
# The saved images are large: removed however the script ends.
trap 'rm -rf "$inputs_dir"' EXIT

# What the scanner may read: the lockfiles with the manifests that say which
# packages are for development, and the exceptions.
for file in backend/uv.lock backend/pyproject.toml asr-env/uv.lock asr-env/pyproject.toml \
	frontend/pnpm-lock.yaml frontend/package.json .trivyignore.yaml; do
	mkdir -p "$inputs_dir/$(dirname "$file")"
	cp "$file" "$inputs_dir/$file"
done

# Save an image to a file the scanner reads, so that it needs no Docker socket.
save() {
	docker image inspect "$2" >/dev/null 2>&1 || docker pull --quiet "$2" >/dev/null
	docker save --output "$inputs_dir/$1.tar" "$2"
}

pinned_image() {
	sed -n "s/^ *image: *\($1:[^ ]*\) *$/\1/p" compose.yaml
}

docker build --quiet --tag nt2w-backend:scan backend >/dev/null
docker build --quiet --tag nt2w-frontend:scan frontend >/dev/null
save backend nt2w-backend:scan
save frontend nt2w-frontend:scan
save postgres "$(pinned_image postgres)"
save redis "$(pinned_image redis)"
images="backend frontend postgres redis"
for image in "$@"; do
	name=$(echo "$image" | tr -c 'A-Za-z0-9.\n' '-')
	save "$name" "$image"
	images="$images $name"
done

# The database is refreshed once a day; this run is the only one with a network.
docker run --rm --user "$(id -u):$(id -g)" --env HOME=/tmp --volume "$cache_dir:/cache" \
	"$TRIVY_IMAGE" image --download-db-only --cache-dir /cache --quiet

trivy() {
	docker run --rm --network none --user "$(id -u):$(id -g)" --env HOME=/tmp \
		--volume "$cache_dir:/cache" \
		--volume "$inputs_dir:/inputs:ro" \
		--volume "$sbom_dir:/sbom" \
		"$TRIVY_IMAGE" "$@" --cache-dir /cache --skip-db-update --quiet
}

# Two gates (spec section 18.5): a HIGH or CRITICAL vulnerability that has a
# fix, and a CRITICAL one with or without a fix, each unless an unexpired
# exception covers it.
failed=0
gates() {
	options="--scanners vuln --exit-code 1 --ignorefile /inputs/.trivyignore.yaml"
	# shellcheck disable=SC2086 # options is a list of options
	trivy "$@" $options --severity HIGH,CRITICAL --ignore-unfixed || failed=1
	# shellcheck disable=SC2086
	trivy "$@" $options --severity CRITICAL || failed=1
}

case "$mode" in
scan)
	for project in backend asr-env frontend; do
		echo "== $project lockfile"
		gates fs --include-dev-deps "/inputs/$project"
	done
	for name in $images; do
		echo "== image $name"
		gates image --input "/inputs/$name.tar"
	done
	;;
sbom)
	rm -f "$sbom_dir"/*.cdx.json # a file from an earlier run would look current
	for name in $images; do
		trivy image --format cyclonedx --output "/sbom/$name.cdx.json" --input "/inputs/$name.tar"
	done
	ls -l "$sbom_dir"
	;;
esac
exit "$failed"
