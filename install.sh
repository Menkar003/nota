#!/bin/bash
# nota: install or update with one command
#   curl -fsSL https://raw.githubusercontent.com/Menkar003/nota/main/install.sh | bash                 YouTube Music
#   curl -fsSL https://raw.githubusercontent.com/Menkar003/nota/main/install.sh | bash -s -- files     YouTube Music + your own files
main() {
	set -euo pipefail
	local what=nota-ytm; case "${1:-}" in files | --files) what=nota; shift ;; esac
	NOTA_TMP=$(mktemp -d); trap 'rm -rf "$NOTA_TMP"' EXIT
	curl -fsSL --retry 5 "${NOTA_SRC:-https://github.com/Menkar003/nota/archive/refs/heads/main.tar.gz}" | tar -xz -C "$NOTA_TMP" --strip-components=1
	bash "$NOTA_TMP/$what/ustanovit.sh" "$@" </dev/null
}
main "$@"
