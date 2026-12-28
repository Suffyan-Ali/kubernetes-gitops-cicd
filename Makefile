SHELL := /bin/bash
export PATH := $(CURDIR)/.tools:$(PATH)

.PHONY: check image e2e publish
check:
	bash scripts/check.sh
image: check
	bash scripts/image.sh
e2e: image
	bash scripts/e2e.sh
publish:
	bash scripts/publish.sh
