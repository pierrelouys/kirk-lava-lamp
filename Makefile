# Convenience wrapper. Always builds with every core (nproc).
JOBS := $(shell nproc)
MAKEFLAGS += -j$(JOBS)

.PHONY: all assets psplink standalone push clean
all: assets standalone

assets:
	python3 tools/gen_assets.py

psplink:
	cmake -S . -B build-psplink -DBUILD_PSPLINK=ON
	cmake --build build-psplink --parallel $(JOBS)

standalone:
	cmake -S . -B build-standalone -DBUILD_STANDALONE=ON
	cmake --build build-standalone --parallel $(JOBS)

push:
	./scripts/build-and-push.sh

clean:
	rm -rf build-psplink build-standalone dist
