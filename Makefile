# Resolve once so subprocesses launched outside the SDK see the same compiler.
ifndef BLOOD
BLOOD := $(firstword $(wildcard .blood-tools/0.0.24/blood ../.blood-tools/0.0.24/blood))
ifeq ($(BLOOD),)
BLOOD := $(shell command -v blood)
endif
endif
export BLOOD
export BLOOD_TOOLCHAIN := local
export BLOOD_OFFLINE := 1
# Blood 0.0.24 requires its cache outside version-controlled source trees.
ifndef CACHE
CACHE := $(if $(XDG_CACHE_HOME),$(XDG_CACHE_HOME),$(HOME)/.cache)/parallax
endif
export CACHE
export BLOOD_CACHE_DIR := $(CACHE)/blood
export TMPDIR := $(CACHE)/tmp
export XDG_CACHE_HOME := $(CACHE)
export __GL_SHADER_DISK_CACHE_PATH := $(CACHE)
INPUTS := $(filter-out %_tests.blood,$(wildcard *.blood */*.blood))
APP := bin/parallax
.PHONY: all prepare run journey check test smoke compare bench scenes
all: $(APP) bin/forge bin/survey
prepare:
	mkdir -p bin "$(BLOOD_CACHE_DIR)" "$(TMPDIR)"
.PHONY: require-blood
require-blood: prepare
	@test -n "$(BLOOD)" || { echo "Install Blood 0.0.24 or set BLOOD to its executable path." >&2; exit 1; }
$(APP): $(INPUTS) *.c *.h graphics/*.c graphics/*.h Makefile | require-blood
	"$(BLOOD)" build --release parallax.main -o $@
bin/routes: $(INPUTS) Makefile | require-blood
	"$(BLOOD)" build --release routes.main -o $@
run: $(APP) bin/forge
	./$(APP)
journey: $(APP)
	./$(APP) --stars 1000000
check: require-blood
	"$(BLOOD)" check
	"$(BLOOD)" lint
	clang -fsyntax-only -std=c17 -Wall -Wextra -Werror *.c graphics/*.c
test: require-blood
	"$(BLOOD)" test
	"$(BLOOD)" test --release
smoke: $(APP)
	SDL_VIDEODRIVER=offscreen SDL_AUDIO_DRIVER=dummy ./$(APP) --game --quality low --fps 30 --frames 30
	SDL_VIDEODRIVER=offscreen SDL_AUDIO_DRIVER=dummy ./$(APP) --scene planet --chart --effects-only --frames 5
	./$(APP) --capture bin/test.png
	./$(APP) --capture bin/routes.png --routes --time 12
	./$(APP) --bench 12
	SDL_VIDEODRIVER=offscreen SDL_AUDIO_DRIVER=dummy ./$(APP) --frames 60 --routes --stars 1000000
	SDL_VIDEODRIVER=offscreen SDL_AUDIO_DRIVER=dummy ./$(APP) --frames 60 --scene planet --edit
	SDL_VIDEODRIVER=offscreen SDL_AUDIO_DRIVER=dummy ./$(APP) --frames 60 --scene flight
	./$(APP) --scene walk --capture bin/walk.png --hud
	./$(APP) --stars 1000000 --replay
	./$(APP) --islands --replay
	./$(APP) --crossing --replay
	./$(APP) --crossing --hud --capture bin/crossing.png
	./$(APP) --icebound --capture bin/icebound.png
scenes: $(APP)
	@set -e; for target in galaxy system planet rings moon scout cinder frost descent flight walk harbor robot; do \
		echo "$$target"; ./$(APP) --bench 120 --stars 1000000 --scene "$$target"; \
	done
compare: bin/routes
	node tools/graph.mjs
bench: $(APP)
	./$(APP) --bench 120
	./$(APP) --bench 120 --stars 1000000
	./$(APP) --physics 120 --stars 1000000

.PHONY: film tour inspect asan
tempest-movie salvage-movie circuit-movie film tour rescue-movie storm-movie icebound-movie islands-movie crossing-movie: SHELL := /bin/bash
ENCODE = ffmpeg -hide_banner -loglevel error -y -f rawvideo -pixel_format rgba -video_size 1600x900 -framerate 30 -i - -vf vflip -c:v libx264 -threads 8 -preset fast -crf 16 -pix_fmt yuv420p -movflags +faststart -an
.PHONY: rescue-movie storm-movie icebound-movie islands-movie crossing-movie
rescue-movie: MISSION := --game
storm-movie: MISSION := --storm
icebound-movie: MISSION := --icebound
islands-movie: MISSION := --islands
crossing-movie: MISSION := --crossing
rescue-movie storm-movie icebound-movie islands-movie crossing-movie: $(APP)
	./$(APP) $(MISSION) --ambience > bin/$(@:-movie=).pcm
	set -o pipefail; ./$(APP) $(MISSION) --tour | $(ENCODE) bin/$(@:-movie=)-silent.mp4
	ffmpeg -hide_banner -loglevel error -y -i bin/$(@:-movie=)-silent.mp4 -f s16le -ar 24000 -ac 2 -i bin/$(@:-movie=).pcm -c:v copy -c:a aac -b:a 128k -movflags +faststart bin/$(@:-movie=).mp4
tour: $(APP)
	./$(APP) --ambience > bin/voyage.pcm
	set -o pipefail; ./$(APP) --tour --stars 1000000 | $(ENCODE) bin/voyage-silent.mp4
	ffmpeg -hide_banner -loglevel error -y -i bin/voyage-silent.mp4 -f s16le -ar 24000 -ac 2 -i bin/voyage.pcm -c:v copy -c:a aac -b:a 128k -movflags +faststart bin/voyage.mp4
.PHONY: circuit-movie salvage-movie tempest-movie
circuit-movie salvage-movie tempest-movie: $(APP)
	@test -n "$(PROJECT)" || { echo "Use make $@ PROJECT=path/to/project"; exit 2; }
	@set -eo pipefail; work=$$(mktemp -d bin/$(@:-movie=).XXXXXXXX); \
	./$(APP) --$(@:-movie=)-replay "$(PROJECT)" --ambience > "$$work/effects.pcm"; \
	./$(APP) --$(@:-movie=)-replay "$(PROJECT)" --quality high --film | $(ENCODE) "$$work/flight.mp4"; \
	ffmpeg -hide_banner -loglevel error -n -i "$$work/flight.mp4" -f s16le -ar 24000 -ac 2 -i "$$work/effects.pcm" -c:v copy -c:a aac -b:a 128k -movflags +faststart "$$work/$(@:-movie=).mp4"; \
	echo "Local recording in $$work/$(@:-movie=).mp4"
film: $(APP)
	set -o pipefail; ./$(APP) --film | $(ENCODE) bin/tidal.mp4
inspect: require-blood
	"$(BLOOD)" profile parallax.main --release --fn swarm.step --asm --limit 2 > bin/step.asm
	grep -m 5 -E 'v(add|mul|div)ps' bin/step.asm
asan: require-blood
	# The native tests use no GL context. Avoid preloading the NVIDIA GLX
	# vendor into test processes, leaving ASan and leak detection enabled.
	env -u __GLX_VENDOR_LIBRARY_NAME "$(BLOOD)" test --asan
	clang -std=c17 -O1 -Wall -Wextra -Werror -fsanitize=address,undefined tools/test_storm.c -lm -o bin/test_storm
	./bin/test_storm
	@set -e; for name in present motion credit passes; do \
		clang -std=c17 -O1 -Wall -Wextra -Werror -fsanitize=address,undefined tools/test_$$name.c -lm -o bin/test_$$name; \
		./bin/test_$$name; \
	done
	python3 -I -B tools/motion_check.py --self-test

.PHONY: measure
measure: $(APP) bin/routes
	node tools/measure.mjs

.PHONY: harbor rescue storm icebound islands crossing road rtx integration blender-test kit engine-bench
engine-bench: require-blood
	"$(BLOOD)" bench engine surface assets swarm routes
rescue: $(APP)
	./$(APP) --game
storm: $(APP)
	./$(APP) --storm
icebound: $(APP)
	./$(APP) --icebound
islands: $(APP)
	./$(APP) --islands
crossing: $(APP)
	./$(APP) --crossing --autoplay

# These launchers do not alter the desktop's power policy or driver settings.
PLAY ?= --hub
road: $(APP)
	./$(APP) $(PLAY) --quality low --fps 30
rtx: $(APP)
	prime-run ./$(APP) $(PLAY) --quality high --fps 60
blender-test: $(APP)
	env -u PARALLAX_PROJECTS PARALLAX_MCP_GL_TEST=1 PARALLAX_MCP_BLENDER_TEST=1 python3 -B tools/test_mcp.py -v
harbor: $(APP)
	./$(APP) --scene harbor --edit
bin/forge: $(INPUTS) Makefile | require-blood
	"$(BLOOD)" build --release forge.main -o $@
bin/survey: $(INPUTS) Makefile | require-blood
	"$(BLOOD)" build --release survey.main -o $@
bin/test_ui: tools/test_ui.c graphics/ui.c graphics/ui.h graphics/ui_font.h graphics/gl_api.c graphics/gl_api.h | prepare
	clang -std=c17 -Wall -Wextra -Werror -O2 tools/test_ui.c graphics/ui.c graphics/gl_api.c -lSDL3 -lGL -lm -o $@
bin/test_material: tools/test_material.c graphics/material.c graphics/material.h graphics/stb_image.h | prepare
	clang -std=c17 -O2 -Wall -Wextra -Werror -ffunction-sections -fdata-sections tools/test_material.c -Wl,--gc-sections -lSDL3 -lm -o $@
.PHONY: hub editor studio-test
hub: $(APP) bin/forge
	./$(APP) --hub
editor: $(APP)
	./$(APP) --editor
studio-test: $(APP) bin/forge bin/survey
	SDL_VIDEODRIVER=offscreen SDL_AUDIO_DRIVER=dummy ./$(APP) --editor-replay
	python3 -B tools/test_player.py -v
	BLOOD="$(BLOOD)" python3 -B tools/test_studio_flow.py -v
	BLOOD="$(BLOOD)" python3 -I -B tools/test_team_flow.py -v
	PARALLAX_MCP_GL_TEST=1 python3 -I -B tools/test_project_mcp.py -v
	BLOOD="$(BLOOD)" python3 -I -B tools/test_build_game.py -v
integration: $(APP) bin/forge bin/survey bin/test_ui bin/test_material
	./bin/test_material
	SDL_VIDEODRIVER=offscreen ./bin/test_ui
	$(MAKE) studio-test
	./bin/survey --all
	python3 -B tools/test_layout.py -v
	python3 -I -B tools/test_sky.py -v
	env -u PARALLAX_PROJECTS PARALLAX_MCP_GL_TEST=1 python3 -B tools/test_mcp.py -v
	python3 -B tools/test_px.py -v
kit: prepare
	python3 -B tools/pack.py
