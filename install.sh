#!/bin/bash
# nota: install or update with one command
#   curl -fsSL https://raw.githubusercontent.com/Menkar003/nota/main/install.sh | bash                 YouTube Music
#   curl -fsSL https://raw.githubusercontent.com/Menkar003/nota/main/install.sh | bash -s -- files     YouTube Music + your own files
main() {
	set -euo pipefail
	local what=nota-ytm; case "${1:-}" in files | --files) what=nota; shift; set -- --files "$@" ;; esac
	NOTA_TMP=$(mktemp -d); trap 'rm -rf "$NOTA_TMP"' EXIT
	local src=${NOTA_SRC:-} repo=https://github.com/Menkar003/nota tag
	if [ -z "$src" ]; then          # the latest release, not whatever is being worked on in main
		tag=$(curl -fsSLI --retry 5 -o /dev/null -w '%{url_effective}' "$repo/releases/latest"); tag=${tag##*/}
		case $tag in '' | *[!0-9]*) echo "nota: can't find the latest release on GitHub, try again later" >&2; exit 1 ;; esac
		src=$repo/archive/refs/tags/$tag.tar.gz
	fi
	curl -fsSL --retry 5 "$src" | tar -xz -C "$NOTA_TMP" --strip-components=1
	if [ -d "$NOTA_TMP/nota-ytm" ]; then          # releases before 6 had two folders
		[ "${1:-}" != --files ] || shift
	else what=nota; fi
	bash "$NOTA_TMP/$what/ustanovit.sh" "$@" </dev/null
}
main "$@"
