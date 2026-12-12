SHELL := /bin/bash

.PHONY: install-hooks lint test

install-hooks:
	@set -e; \
		dir=$$(git rev-parse --git-path hooks); \
		mkdir -p "$$dir"; \
		for script in hooks/*; do \
			[ -f "$$script" ] || continue; \
			name=$${script##*/}; \
			target="$$dir/$${name%.sh}"; \
			[ "$$script" -ef "$$target" ] || ln -sT "$(CURDIR)/$$script" "$$target"; \
		done

lint:
	ansible-playbook -i localhost, --syntax-check playbooks/livecd.yaml

# requires python-pytest
test:
	python3 -B -m pytest -q tests

# requires qemu-system-x86_64, edk2-ovmf and python-pexpect
.PHONY: test-qemu
test-qemu: export ISO ?= $(lastword $(wildcard iso/archlinux-????.??.??-x86_64.iso))
test-qemu:
	@set -o pipefail; python3 -u tests/qemu/qemu_install_dry_run.py 2>&1 | tee lastTestQemu.log
