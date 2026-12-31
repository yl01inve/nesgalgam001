# Game Boy (DMG) build for nesgalgam001.
#
# Requirements:
#   * GBDK-2020 4.6.0 at /opt/gbdk (or set GBDK_HOME)
#   * python3 with numpy + Pillow
#   * pyboy (only for `make verify`)
#
# Outputs:
#   build/nesgalgam001.gb   (and a copy at ../nesgalgam001.gb)

GBDK_HOME ?= /opt/gbdk
PYTHON ?= python3
ROM := ../nesgalgam001.gb

export GBDK_HOME

.PHONY: all rom verify clean

all: rom

rom:
	$(PYTHON) tools/build_gb.py

verify: rom
	$(PYTHON) tools/verify_gb.py --shots-dir ../verify/gb

clean:
	rm -rf build $(ROM)
