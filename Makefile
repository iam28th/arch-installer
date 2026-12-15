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
	python3 -m pytest -q tests

# requires qemu-system-x86_64, edk2-ovmf and python-pexpect
# saves the bootable disk as tests/qemu/arch.raw
.PHONY: test-qemu
test-qemu: export ISO ?= $(lastword $(wildcard iso/archlinux-????.??.??-x86_64.iso))
test-qemu:
	@set -o pipefail; python3 -u tests/qemu/qemu_install.py 2>&1 | tee lastTestQemu.log

.PHONY: podman-import-image podman-raw podman-full test-molecule
podman-import-image podman-raw podman-full test-molecule: export ARCH_IMAGE := localhost/arch-ansible:latest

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

# inspect the configured system using the same settings as molecule
podman-full: podman-import-image
	@$(PODMAN_SHELL) --workdir /root/installer \
		--volume "$(CURDIR)/molecule/default/packages.toml:/root/installer/packages.toml:ro" \
		--env ARCH_INSTALLER_CONFIG=/root/installer/molecule/default/config.toml \
		"$$ARCH_IMAGE" /bin/bash -c 'ansible-playbook -i localhost, playbooks/target.yaml && exec /bin/bash'

# molecule defaults to the shorter file extension for scenario discovery
test-molecule: export MOLECULE_GLOB := molecule/*/molecule.yaml
test-molecule: podman-import-image
	@molecule test
