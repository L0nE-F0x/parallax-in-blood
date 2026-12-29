# Hear a replay

Use `project_replay` to listen to a decision, impact or missed cue in a data-only game. The result is a stereo WAV and an `audio` report with the same final tick and digest as the ordinary replay. You can hear it without opening a window, attaching a GPU or choosing an audio device.

This renders the native player's built-in effects, project effect overrides, triggered effects, voices and loops. The soundtrack, menu actions and live device buffering are outside the preview. Browser players use a different Web Audio synthesizer, panning law and retrigger policy. To check a browser mix, [play the export](#check-the-browser-export).

## Try one change

Look for `audio` in `tools/list`. For a disposable example create a starter with `project_create` and `{"project":"Ferry","template":"game","world":"grid"}`. Inspect the revision and placements with `project_inspect`. The starter has the player at (0, 8) and the hazard at #5. Pin the inspected revision when sharing a project.

In `project_replay` try an edit that moves the hazard into the player's path. The replay keeps these edits private.

```json
{
  "project": "Ferry",
  "seed": 1,
  "operations": [
    {"op":"edit","id":5,"name":"Thorns","x":0,"z":8},
    {"op":"component","id":5,"role":"hazard","motion":"still","lift":0,"value":1}
  ],
  "plan": {"steps":[{"ticks":120}]},
  "audio": {"from":0,"ticks":120,"cue":"hit"},
  "include_image": false
}
```

Listen for an impact. In `audio.events` look for a hit at tick 1 from Thorns #5. The event is due at frame 200. The next mix block begins at frame 256. Compare `audio.onset_frame` with both. Remove `cue` for the complete effects and voice mix. To check whether the hit actually took health, use [tick inspection](INSPECT.md) on the same run. To see the impact too, use `"include_image":true` and `"moments":["1"]`. Each event supplies a `moment` for this purpose.

* `from` starts at an absolute tick, default 0. Pick a tick through the last played tick. A plan contains at most 72,000 ticks. A game with several grid levels needs a single `level`. Custom Blood code and streamed worlds do not support this preview.
* `ticks` is the clip length from 1 to 360, default 120. A second is 120 ticks. The mix plays out the requested length even after the plan or game ends. Effects can decay and loops keep running at their last position. No more simulation ticks or events are invented.
* Optional `cue` solos one type for the entire replay. Use `dash`, `collect`, `hit`, `defeat`, `press`, `win`, `lose`, `shoot`, `jump`, `land`, `open`, `checkpoint`, `key`, `power`, `spawn`, `push`, `respawn`, `spark`, `message` or `clock`. A solo excludes rule sounds and other cues, so voice allocation can change. The last three are built in and have no project override.
* The preview uses the same packed payload, seed and controls as the replay. A pilot's recorded plan also works. Imported files use the project's authenticated WAV, including when an export would stream a compressed original. No path, URL or output file is accepted from a client.

## Read the evidence

`from` and `ticks` define the mix interval. `run_ticks` and `digest` refer to the complete underlying simulation. `sha256` identifies the returned WAV. The file holds 24,000 frames per second, two signed 16-bit samples per frame, at most 288,044 bytes.

* `events` shows the first 23 requests and the latest, up to 24 total. `requests` counts the requests in the interval, `events_more` counts omitted entries. Each entry has an absolute `tick`, an event, its due `frame` in the clip, its scheduled `mix_frame` and the mixer `result`. ID, name, role, sound ID, sound name, position, pan, distance gain and rule text appear when available. `id` refers to a game object, `sound` to a sound asset. A message's `text` number is separate.
* `onset_frame`, `onset_tick` and `onset_ms` mark the first channel sample above 33 PCM units, about −60 dBFS. They are absent below the threshold. `peak_frame` and `peak_tick` locate the first highest absolute sample, `peak_pcm` reports its magnitude and `peak_db` its level in dBFS. `silent` indicates exact digital silence. On silence, `silence` suggests what to check. An already playing sound can put onset before the first request in this window. Solo one cue to investigate.
* `peak_before_clamp` measures the combined effect and file signals before 16-bit conversion, where 1 is full scale. `clipped` counts out-of-range channel samples. Compare the solo and full mix before changing a volume.
* `muted` counts deliberate zero mappings and zero file volumes. A missing cue override uses the built-in effect and reports `fallback`. A missing rule sound stays silent. `unavailable` counts these unavailable sources. Invalid content, changed hashes and redirected files fail the preview.
* `layers_dropped` counts built-in layers rejected at the 24-layer limit. At 16 simultaneous imported effects and voices the player fades an older effect. A new voice interrupts the previous voice. `effects_replaced` and `voices_interrupted` count those fades. Affected rows name the displaced sound ID. `full_event_ticks` counts full 32-event queues. A full queue can hide further requests, so the count is a warning.
* `carried_voices` describes sounds already active around the start of the window. `deferred` counts requests scheduled beyond the last output frame. Extend the window to hear them.

## Find an impact buried in the mix

Start with the complete mix, omitting `cue`. Check `stereo[0]` for the left
channel and `stereo[1]` for the right. Each reports `peak_pcm` and `rms_pcm`
in 16-bit sample units after clamping, and `clipped` as the number of
out-of-range samples before clamping. On overload `first_clip_frame`
gives the first affected stereo frame in the excerpt. Use
`first_clip_tick` to inspect that absolute tick in the replay.

The native mixer contributes two signals before the output clamp.
`builtin` contains synthesized cues. `files` contains the combined project
effects, loops and speech after their shared soft limiter. Each reports
`rms` relative to full scale across both channels and the whole window,
including silence. A file replacing a built-in hit appears in `files`.

* `overlap_ticks` counts the 200-frame ticks where both signals reach
  0.001 RMS (−60 dBFS). A block can cross a tick boundary.
* Each signal's `quiet_ticks` counts those overlapping ticks where its
  RMS is at most a quarter of the other's, about 12 dB lower. When
  positive, `first_quiet_tick` locates the first such absolute tick.
* A level difference alone cannot prove that a player missed a cue.
  Listen to the excerpt. Compare a solo, for example `"cue":"hit"`.
  For a weak built-in hit during a loud loop, lower the loop's volume
  in a disposable copy and repeat the same plan. Two sounds on the
  same signal cannot be distinguished by this measurement.

The measurements use one pass of the ordinary replay mix and include
only requested frames. Soloing can change which effects or voices start.
The browser player has its own signal path. These fields describe the
native WAV even when the replay also requests a browser frame.

## Timing and limits

Each tick occupies 200 frames. Native mixing runs in 256-frame blocks on the absolute timeline. A request starts on the first block boundary at or after its tick, up to 255 frames later. The actual onset also depends on the waveform. The mixer reconstructs the prefix from tick zero so adjacent pages agree, including inside a decay or a loop. The timing describes offline rendering. Live scheduling and device latency vary.

The preview stages at most 32 MiB of referenced effects and voices. Each mixed block costs 256 times the sum of one, the active built-in layer count and three times the imported voice and loop count. The prefix and window together have a budget of 24 million of these units. The helper also imposes a 20 second subprocess limit. If the mix exceeds a limit, select a single cue or start earlier. Failed previews return no partial clip and write no project data.

The SDK helper calls `bin/parallax --replay-audio ROOT SEED FROM TICKS all|CUE` on its private input folder. This command reads only its staged `game.bin`, `plan.json`, sound entries in `parallax.json` and their local WAVs. Its private stdout is a single JSON line followed by WAV bytes. An exported player rejects this SDK command.

Build `bin/parallax` and `bin/play`, then run `python3 -IB tools/test_replay_audio.py -v` and `blood test play parallax -k "replay audio" --release` to check the clock, native mixer, precision, rejected inputs and a disposable starter.

## Check the browser export

A game's first impact can happen just one tick after the player presses Start. The browser accepts that first cue as soon as the audio context is running, even in the first 45 ms. It still suppresses repeats of the same cue within 45 ms. A restart or level change clears the gameplay cooldowns. A file still decoding at the moment of an effect cue can leave the built-in effect audible in its place.

To compare the two players, build the native tools above and run `make play-web`. Set `PARALLAX_CHROME` and `PARALLAX_PLAYWRIGHT` to the Chrome executable and installed Playwright module. Run these checks in the SDK.

```sh
node browser/play/checks/mixer.mjs
python3 -IB tools/test_web_replay_audio.py -v
```

The test creates a temporary project library and exports playable single-file HTML. It drives the ordinary player with a virtual gamepad at 60 frames per second. Chromium renders the player's Web Audio graph to stereo at 48 kHz using `OfflineAudioContext`. The clock stops between frames for file decoding. The menu click is excluded and the games have no soundtrack. The visual `seek` player stays silent.

For each run, the test compares the final simulation tick, result and digest with Blood. It checks that a tick-one impact sounds, a replacement file plays, and an explicit zero stays silent. In *Relay*, two beacons look alike. A loop on the left guides the player west while a voice interrupts another. The test follows the sound, goes the wrong way and waits too long. It measures the left and right channels, the quieter loop during speech and the stop after each voice.

These fixtures allow a 26 ms difference in built-in onset, 21 ms for a decoded effect and 37 ms for a loop that takes another frame to prepare. These tolerances cover frame delivery, mixer blocks and the browser compressor. The opening camera can change the stereo balance, and the synthesizers have different timbres. The test excludes browser autoplay restrictions, download time and speaker latency.

## Live desktop playback during a slow frame

The desktop mixer writes interleaved stereo in blocks of 256 frames at
24 kHz. It measures how many source frames SDL consumed between refills.
The ordinary target is seven blocks (74.7 ms). When the last draw nearly
exhausted that reserve, it keeps up to fourteen blocks (149.3 ms) with a
partial-block overshoot below 10.7 ms. The target drops by one block for
each second of stable consumption. A stopped device cannot advance
the decay merely by being polled.

This trades some response time for continuity on a loaded renderer. A sudden
stall longer than the reserve can still cause silence. Offline WAV output
does not include device starvation, resampling, speakers or display latency.
Run `python3 -IB tools/test_live.py -k long_render -v` with both players
built to compare a repeatable device drain schedule and the mixed samples.
