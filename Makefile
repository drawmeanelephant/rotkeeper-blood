BLOOD_SRC ?= ../blood
BLOOD_REV := 65f0680bede8952f5e9ae001df9446efc284dfcc
.PHONY: build test check prepare
build: prepare
	blood build rk.main -o rotkeeper-blood
test: prepare
	blood test app
check: prepare
	blood check app
	blood lint app
prepare: vendor/$(BLOOD_REV)
	@test "$$(blood --version)" = 'blood 0.0.19 (#54f5e63e, store vintage #c0ae8ad1)' || { echo 'Expected Blood 0.0.19 #54f5e63e'; exit 1; }
vendor/$(BLOOD_REV):
	mkdir -p vendor
	git -C "$(BLOOD_SRC)" archive $(BLOOD_REV) pkg/ansi pkg/md pkg/yaml pkg/tar pkg/zip LICENSE THIRD-PARTY-NOTICES.md UNICODE-LICENSE.txt > vendor/packages.tar
	tar xf vendor/packages.tar -C vendor
	touch $@

.PHONY: integration differential
integration: build
	python3 tests/integration.py
differential: build
	DIFFERENTIAL=1 python3 tests/integration.py
