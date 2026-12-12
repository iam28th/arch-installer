.PHONY: install-hooks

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
