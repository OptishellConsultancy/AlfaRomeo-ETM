# Custom FFC build front-end.
#
# Produces an UNAUTHENTICATED CANDIDATE and (optionally) a TEST-KEY signature.
# It never yields a vehicle-installable release: the ETM trusts only the OEM key,
# for which no owner route exists (see docs/A90_FFC_Repack_Pipeline.md). Nothing
# here forges or bypasses a signature (AGENTS.md).
#
# Usage:
#   make build   STOCK_BIN=/path/stock.bin MANIFEST=/path/ETM_FFC.xml COMPANION=/path/liba90_fullscreen.so.1
#                Add A90_RUNTIME_ROOT=/path/to/extracted/ev_fs for the offline projection bench image.
#   make sign                       # signs OUT_DIR/CUSTOM_FFC.xml with a generated TEST key
#   make sign    KEY=/path/key.pem  # ...or with a key you supply (test key)
#   make all     STOCK_BIN=... MANIFEST=... COMPANION=...
#   make verify
#   make gui
#   make clean

OUT_DIR    ?= out
HERE       := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))
EXTRACTION := $(HERE)../extraction
PY         ?= python3

CUSTOM_XML    := $(OUT_DIR)/CUSTOM_FFC.xml
CUSTOM_BIN    := $(OUT_DIR)/CUSTOM.bin
SIGNED_XML    := $(OUT_DIR)/CUSTOM_FFC.signed.xml
TEST_KEY      := $(OUT_DIR)/test_rsa2048.pem
KEY           ?=

.PHONY: deps build sign all verify gui clean help

help:
	@sed -n '2,16p' $(lastword $(MAKEFILE_LIST))

deps:
	bash "$(HERE)preflight.sh"

build: deps
	@test -n "$(STOCK_BIN)" -a -n "$(MANIFEST)" -a -n "$(COMPANION)" \
	  || { echo "set STOCK_BIN=, MANIFEST=, COMPANION="; exit 2; }
	STOCK_BIN="$(STOCK_BIN)" MANIFEST="$(MANIFEST)" COMPANION="$(COMPANION)" \
	  OUT_DIR="$(OUT_DIR)" A90_RUNTIME_ROOT="$(A90_RUNTIME_ROOT)" bash "$(HERE)build_custom_ffc.sh"

verify:
	$(PY) "$(EXTRACTION)/ffc_container.py" verify "$(CUSTOM_XML)" "$(CUSTOM_BIN)"

sign:
	@test -f "$(CUSTOM_XML)" || { echo "run 'make build' first"; exit 2; }
ifeq ($(strip $(KEY)),)
	$(PY) "$(EXTRACTION)/ffc_sign.py" "$(CUSTOM_XML)" "$(SIGNED_XML)" --gen-test-key "$(TEST_KEY)"
else
	$(PY) "$(EXTRACTION)/ffc_sign.py" "$(CUSTOM_XML)" "$(SIGNED_XML)" --key "$(KEY)"
endif

all: build sign

gui: deps
	$(PY) "$(HERE)ffc_build_gui.py"

clean:
	rm -rf "$(OUT_DIR)"
