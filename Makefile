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
	# -n for noexec
	bash -n install.sh

# requires python-pytest
test:
	python3 -m pytest -q tests

# requires qemu-system-x86_64, edk2-ovmf and python-pexpect
# if all tests succeed, saves the bootable disk as tests/qemu/arch.raw
.PHONY: test-qemu
test-qemu: export ISO ?= $(lastword $(wildcard iso/archlinux-????.??.??-x86_64.iso))
test-qemu: export PYTHONPATH := tests/qemu
test-qemu:
	@: > lastTestQemu.log
	@set -o pipefail; python3 -u -m missing_package.qemu_install 2>&1 | tee -a lastTestQemu.log
	@set -o pipefail; python3 -u -m boot.qemu_install 2>&1 | tee -a lastTestQemu.log

.PHONY: podman-import-image podman-raw test-podman
podman-import-image podman-raw test-podman: export ARCH_IMAGE := localhost/arch-ansible:latest

# requires podman and guestfish from libguestfs; reuse the last successful qemu installation
# guestfish sees the first disk as /dev/sda; mount only the root partition
# exclude the serial login enabled solely for the qemu boot check
podman-import-image:
	@if [[ ! -s tests/qemu/arch.raw ]]; then \
		echo 'Missing installation image. Run `make test-qemu` once.' >&2; \
		exit 1; \
	fi
	@if [[ ! -e tests/qemu/.imported ]]; then \
		echo "First import of arch.raw as $$ARCH_IMAGE"; \
	elif [[ tests/qemu/arch.raw -nt tests/qemu/.imported ]]; then \
		echo "Newer arch.raw detected. Updating $$ARCH_IMAGE"; \
	elif podman image exists "$$ARCH_IMAGE"; then \
		echo "Reusing cached Podman image $$ARCH_IMAGE"; \
		exit 0; \
	else \
		echo "Podman image $$ARCH_IMAGE is missing. Importing arch.raw"; \
	fi; \
	set -o pipefail; \
	guestfish --ro --format=raw -a tests/qemu/arch.raw -m /dev/sda2 \
		tar-out / - numericowner:true xattrs:true \
		excludes:./etc/systemd/system/getty.target.wants/serial-getty@ttyS0.service \
		| podman import - "$$ARCH_IMAGE" && touch tests/qemu/.imported

# exit bash to discard the container and its changes
PODMAN_SHELL := podman run --rm -it --pull=never --no-hostname \
	--cap-add=SYS_ADMIN --volume "$(CURDIR):/root/installer:ro"

podman-raw: podman-import-image
	@$(PODMAN_SHELL) "$$ARCH_IMAGE" /bin/bash

# reuse the imported bootable system and configure it once in a disposable container
# VERIFY=0 to skip verify.py checks
# KEEP=1 keep an interactive shell open after test run
test-podman: export VERIFY ?= 1
test-podman: export KEEP ?= 0
test-podman: podman-import-image
	@$(if $(filter 1,$(KEEP)),$(PODMAN_SHELL),$(filter-out -it,$(PODMAN_SHELL))) --workdir /root/installer \
		--volume "$(CURDIR)/tests/assets/packages.toml:/root/installer/packages.toml:ro" \
		--env ARCH_INSTALLER_CONFIG=/root/installer/tests/assets/config.toml \
		--env VERIFY --env KEEP \
		"$$ARCH_IMAGE" /bin/bash -c '\
			status=0; \
			python3 scripts/configure_target.py || status=$$?; \
			if [[ $$status == 0 && $$VERIFY == 1 ]]; then \
				python3 tests/podman/verify.py || status=$$?; \
			fi; \
			if [[ $$KEEP == 1 ]]; then /bin/bash -i; fi; \
			exit "$$status"'
