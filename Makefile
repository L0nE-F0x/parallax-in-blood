BLOOD ?= $(if $(wildcard .blood-tools/0.0.26/blood),.blood-tools,../.blood-tools)/0.0.26/blood
export BLOOD_TOOLCHAIN := local
export BLOOD_OFFLINE := 1
CACHE ?= $(shell cd ../.. && pwd)/.parallax-cache
export BLOOD_CACHE_DIR := $(CACHE)/blood
export TMPDIR := $(CACHE)/tmp
export XDG_CACHE_HOME := $(CACHE)
export __GL_SHADER_DISK_CACHE_PATH := $(CACHE)
INPUTS := $(filter-out %_tests.blood,$(wildcard *.blood */*.blood))
APP := bin/parallax
.PHONY: all prepare run journey check test smoke compare bench scenes
all: $(APP) bin/forge bin/survey bin/play bin/character bin/sound bin/picture
prepare:
	mkdir -p bin "$(BLOOD_CACHE_DIR)" "$(TMPDIR)"
$(APP): $(INPUTS) *.c *.h graphics/*.c graphics/*.h Makefile | prepare
	"$(BLOOD)" build --release parallax.main -o $@
bin/routes: $(INPUTS) Makefile | prepare
	"$(BLOOD)" build --release routescli.main -o $@
run: $(APP) bin/forge
	./$(APP)
journey: $(APP)
	./$(APP) --stars 1000000
check: prepare
	"$(BLOOD)" check
	"$(BLOOD)" lint
	clang -fsyntax-only -std=c17 -Wall -Wextra -Werror *.c graphics/*.c
test: prepare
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
inspect: prepare
	"$(BLOOD)" profile parallax.main --release --fn swarm.step --asm --limit 2 > bin/step.asm
	grep -m 5 -E 'v(add|mul|div)ps' bin/step.asm
asan: prepare
	# The native tests use no GL context. Avoid preloading the NVIDIA GLX
	# vendor into test processes, leaving ASan and leak detection enabled.
	env -u __GLX_VENDOR_LIBRARY_NAME "$(BLOOD)" test --asan
	clang -std=c17 -O1 -Wall -Wextra -Werror -fsanitize=address,undefined tools/test_storm.c -lm -o bin/test_storm
	./bin/test_storm
	@set -e; for name in present motion passes actors; do \
		clang -std=c17 -O1 -Wall -Wextra -Werror -fsanitize=address,undefined tools/test_$$name.c -lm -o bin/test_$$name; \
		./bin/test_$$name; \
	done
	python3 -I -B tools/motion_check.py --self-test

.PHONY: measure
measure: $(APP) bin/routes
	node tools/measure.mjs

.PHONY: harbor rescue storm icebound islands crossing road rtx integration blender-test kit engine-bench
engine-bench: prepare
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
bin/forge: $(INPUTS) Makefile | prepare
	"$(BLOOD)" build --release forgecli.main -o $@
bin/survey: $(INPUTS) Makefile | prepare
	"$(BLOOD)" build --release survey.main -o $@
bin/play: $(INPUTS) Makefile | prepare
	"$(BLOOD)" build --release playtest.main -o $@
# Measures a sound file for those who cannot hear it.
bin/sound: $(INPUTS) Makefile | prepare
	"$(BLOOD)" build --release soundcli.main -o $@
# Reads the pictures of other programs for an import.
bin/picture: $(INPUTS) picturecli/picture.c graphics/stb_image.h Makefile | prepare
	"$(BLOOD)" build --release picturecli.main -o $@
bin/character: $(INPUTS) Makefile | prepare
	"$(BLOOD)" build --release character.main -o $@
# The browser runs the same rules as the desktop player.
.PHONY: play-web
play-web: prepare
	"$(BLOOD)" build playweb --target wasm32-unknown-unknown --emit cdylib --release --opt 2 --lto full -o browser/play/play.wasm
# The game player with no C of ours: host/ and player/ in place of every C file.
bin/player: $(INPUTS) tools/build_player.py Makefile | prepare
	BLOOD="$(BLOOD)" python3 -B tools/build_player.py $@
.PHONY: parity
parity: $(APP) bin/player
	python3 -B tools/test_blood_player.py
	python3 -B tools/test_live.py
	python3 -IB tools/test_live_checkpoint.py
# The light of a game, one shader text for both players.
.PHONY: play-look
play-look:
	node browser/play/embed.mjs
# Large worlds: the same decisions, and one shader source for both hosts.
.PHONY: regions-web regions-test regions-host
regions-web: prepare
	"$(BLOOD)" build regionsweb --target wasm32-unknown-unknown --emit cdylib --release -o browser/regions/regions.wasm
	node browser/regions/embed.mjs
regions-test: $(APP) bin/forge
	"$(BLOOD)" test regions
	python3 -I -B tools/test_regions.py -v
	node browser/regions/test.mjs
# Real files and drawing. Needs a GPU.
regions-host: $(APP) bin/forge
	python3 -I -B tools/test_regions_host.py -v
bin/test_ui: tools/test_ui.c graphics/ui.c graphics/ui.h graphics/ui_font.h graphics/gl_api.c graphics/gl_api.h | prepare
	clang -std=c17 -Wall -Wextra -Werror -O2 tools/test_ui.c graphics/ui.c graphics/gl_api.c -lSDL3 -lGL -lm -o $@
bin/test_material: tools/test_material.c graphics/material.c graphics/material.h graphics/actors.h graphics/stb_image.h | prepare
	clang -std=c17 -O2 -Wall -Wextra -Werror -ffunction-sections -fdata-sections tools/test_material.c -Wl,--gc-sections -lSDL3 -lm -o $@
bin/cast_view: tools/cast_view.c graphics/actors.h graphics/material.c graphics/material.h graphics/mesh.c graphics/mesh.h graphics/gl_api.c graphics/gl_api.h | prepare
	clang -std=gnu17 -O2 -Wall -Wextra -Werror tools/cast_view.c -lSDL3 -lGL -lm -o $@
.PHONY: hub editor studio-test web-test
web-test: prepare $(APP) bin/forge bin/character bin/cast_view bin/play bin/sound bin/picture bin/player
	node browser/play/test_runtime.mjs
	node browser/play/checks/rows.mjs
	node browser/play/embed.mjs --check
	node browser/play/checks/test.mjs
	node browser/play/checks/orders.mjs
	node browser/play/checks/far.mjs
	node browser/play/checks/gltime.mjs
	node browser/play/checks/gputime.mjs
	node browser/play/checks/controls.mjs
	node browser/play/checks/light.mjs
	node browser/play/checks/figures.mjs
	node browser/play/checks/mixer.mjs
	BLOOD="$(BLOOD)" python3 -I -B tools/test_game_code.py -v
	BLOOD="$(BLOOD)" python3 -I -B tools/test_game_guide.py -v
	python3 -I -B tools/test_levels.py -v
	python3 -I -B tools/test_web_levels.py -v
	python3 -I -B tools/test_web_sounds.py -v
	python3 -I -B tools/test_web_replay_audio.py -v
	python3 -I -B tools/test_web_code.py -v
	python3 -I -B tools/test_web_shop.py -v
	python3 -I -B tools/test_level_tools.py -v
	python3 -I -B tools/test_two_writers.py -v
	python3 -I -B tools/test_world_tools.py -v
	python3 -I -B tools/test_site.py -v
	PARALLAX_MCP_GL_TEST=1 python3 -I -B tools/test_effects.py -v
	python3 -I -B tools/test_bodies.py -v
	python3 -I -B tools/test_voyage.py -v
	python3 -I -B tools/test_travel.py -v
	python3 -I -B tools/test_town.py -v
	python3 -I -B tools/test_acting.py -v
	PARALLAX_MCP_GL_TEST=1 python3 -I -B tools/test_close_up.py -v
	PARALLAX_MCP_GL_TEST=1 python3 -I -B tools/test_far_models.py -v
	PARALLAX_MCP_GL_TEST=1 python3 -I -B tools/test_workshop.py -v
	PARALLAX_MCP_GL_TEST=1 python3 -I -B tools/test_cuts.py -v
	python3 -I -B tools/test_land.py -v
	python3 -I -B tools/test_figures.py
	python3 -I -B tools/test_atmosphere.py
	python3 -I -B tools/test_ground.py
	python3 -I -B tools/test_code_tools.py -v
	python3 -B tools/test_character.py
	python3 -B tools/test_rig.py
	python3 -I -B tests/layer/check.py
	python3 -B tools/test_adopt_glb.py
	python3 -B tools/test_intake.py
	python3 -B tools/test_intake_more.py
	python3 -B tools/test_drawn_import.py
	python3 -B tools/test_intake_tools.py
	python3 -B tools/test_origins.py
	node browser/skin/test_character.mjs
	node browser/skin/test_parts.mjs
	node browser/levels/test.mjs
	python3 -I -B tools/test_web_campaign.py -v
	python3 -B tools/test_crowd_hosts.py
	python3 -I -B tools/test_web_inspect.py -v
	node browser/guest/test.mjs
	node browser/guest/test_keeper.mjs
	node browser/guest/test_replay.mjs
	node browser/skin/test.mjs
	node browser/skin/test_actors.mjs
	python3 -I -B browser/guest/test_build.py -v
	python3 -I -B tools/test_web_folder.py -v
	python3 -I -B tools/test_web_serve.py -v
	node browser/engine/test_scene.mjs
	node browser/railway/test_world.mjs
	node browser/railway/test_props.mjs
	node browser/gallery/test.mjs
	node browser/crew/test.mjs
	node browser/runner/test.mjs
	python3 -I -B tools/test_web_fit.py -v
	python3 -I -B tools/test_web_pack.py -v
	python3 -I -B tools/test_web_export.py -v
hub: $(APP) bin/forge
	./$(APP) --hub
editor: $(APP)
	./$(APP) --editor
studio-test: $(APP) bin/player bin/forge bin/survey bin/play bin/character bin/picture
	SDL_VIDEODRIVER=offscreen SDL_AUDIO_DRIVER=dummy ./$(APP) --editor-replay
	python3 -B tools/test_player.py -v
	python3 -I -B tools/test_sounds.py -v
	python3 -I -B tools/test_sound_tools.py -v
	BLOOD="$(BLOOD)" python3 -B tools/test_studio_flow.py -v
	BLOOD="$(BLOOD)" python3 -B tools/test_play_flow.py -v
	BLOOD="$(BLOOD)" python3 -IB tools/test_save_conflict.py -v
	BLOOD="$(BLOOD)" python3 -B tools/test_code_desktop.py -v
	BLOOD="$(BLOOD)" python3 -I -B tools/test_team_flow.py -v
	PARALLAX_MCP_GL_TEST=1 python3 -I -B tools/test_project_mcp.py -v
	PARALLAX_MCP_GL_TEST=1 python3 -I -B tools/test_levels.py -v
	PARALLAX_MCP_GL_TEST=1 python3 -I -B tools/test_game_mcp.py -v
	python3 -I -B tools/test_observe.py -v
	python3 -I -B tools/test_replay_audio.py -v
	BLOOD="$(BLOOD)" python3 -I -B tools/test_build_game.py -v
integration: $(APP) bin/player bin/forge bin/survey bin/test_ui bin/test_material
	./bin/test_material
	SDL_VIDEODRIVER=offscreen ./bin/test_ui
	$(MAKE) studio-test
	$(MAKE) parity
	./bin/survey --all
	python3 -B tools/test_layout.py -v
	python3 -B tools/test_samples.py -v
	python3 -I -B tools/test_sky.py -v
	env -u PARALLAX_PROJECTS PARALLAX_MCP_GL_TEST=1 python3 -B tools/test_mcp.py -v
	python3 -B tools/test_px.py -v
	python3 -I -B tools/test_offline.py -v
	python3 -I -B tools/test_blood_watch.py -v
	PARALLAX_MCP_GL_TEST=1 python3 -I -B tools/test_connect.py -v
	PARALLAX_MCP_GL_TEST=1 python3 -I -B tools/test_generate.py -v
kit: prepare
	python3 -B tools/pack.py
