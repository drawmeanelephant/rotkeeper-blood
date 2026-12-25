BLOOD_SRC ?= ../blood
BLOOD_REV := 65f0680bede8952f5e9ae001df9446efc284dfcc
PREFIX ?= /usr/local
.PHONY: build test check prepare install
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
	git -C "$(BLOOD_SRC)" archive $(BLOOD_REV) pkg/ansi pkg/md pkg/yaml pkg/xml pkg/tar pkg/zip pkg/git pkg/diff pkg/walk LICENSE THIRD-PARTY-NOTICES.md UNICODE-LICENSE.txt > vendor/packages.tar
	tar xf vendor/packages.tar -C vendor
	grep -v 'test_deps:' vendor/pkg/diff/package.blood > vendor/pkg/diff/package.blood.tmp && mv vendor/pkg/diff/package.blood.tmp vendor/pkg/diff/package.blood
	python3 -c 'from pathlib import Path; p=Path("vendor/pkg/xml/package.blood"); s=p.read_text(); i=s.find("    batches: ["); j=s.find("    ]\n", i); p.write_text(s[:i]+s[j+6:] if i>=0 else s)'
	find vendor/pkg/diff vendor/pkg/git vendor/pkg/walk -name '*_tests.blood' -delete
	rm -rf vendor/pkg/diff/test
	touch $@

.PHONY: integration differential benchmark reproduce
integration: build
	python3 tests/integration.py
differential: build
	DIFFERENTIAL=1 python3 tests/integration.py
benchmark: build
	python3 tests/benchmarks.py
reproduce:
	BLOOD_SRC="$(BLOOD_SRC)" python3 tests/reproducibility.py
install: build
	install -d "$(DESTDIR)$(PREFIX)/bin"
	install -m 0755 rotkeeper-blood "$(DESTDIR)$(PREFIX)/bin/rotkeeper-blood"
