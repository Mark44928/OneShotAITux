PREFIX ?= /data/data/com.termux/files/usr
BINDIR ?= $(PREFIX)/bin

.PHONY: check install uninstall

check:
	python3 -m py_compile ohait.py tests/test_ohait.py && echo "compile: OK"
	python3 tests/test_ohait.py

install:
	install -m 755 ohait.py $(DESTDIR)$(BINDIR)/ohait

uninstall:
	rm -f $(DESTDIR)$(BINDIR)/ohait
