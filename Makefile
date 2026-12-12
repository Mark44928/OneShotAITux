PREFIX ?= /data/data/com.termux/files/usr
BINDIR ?= $(PREFIX)/bin

.PHONY: check install uninstall

check:
	python3 -m py_compile ohaitux.py tests/test_ohaitux.py && echo "compile: OK"
	python3 tests/test_ohaitux.py

install:
	install -m 755 ohaitux.py $(DESTDIR)$(BINDIR)/ohaitux

uninstall:
	rm -f $(DESTDIR)$(BINDIR)/ohaitux
