# Third-party notices and release inventory

The [repository license](LICENSE) accompanies the Parallax kit. Keep the third-party notices with authorized copies and review additions for each target. Check the rights to your own project files, sounds and samples separately.

## Browser player

The runner embeds [Anton](browser/arcade/anton-LICENSE.txt) by the Anton Project Authors and [Barlow](browser/arcade/barlow-LICENSE.txt) by the Barlow Project Authors. The WOFF2 files came from the local Railrift trial. Both use the SIL Open Font License 1.1. The offline HTML includes those notices. Course data, Hachi and music belong to separate projects and stay outside the SDK kit. Review project inputs separately before distribution.

## Included code and resources

- [stb_image v2.30](graphics/stb_image.h) decodes PNG and JPEG. The unmodified header is from [nothings/stb at f056911](https://github.com/nothings/stb/blob/f0569113c93ad095470c54bf34a17b36646bbbb5/stb_image.h), SHA-256 `594c2fe35d49488b4382dbfaec8f98366defca819d916ac95becf3e75f4200b3`. The header contains the upstream dual license. Its MIT alternative is reproduced below for compiled players.
- The generated [UI atlas](shaders/ui_font.bin) and [Welcome title](shaders/title.bin) use DejaVu Sans and DejaVu Sans Mono, including bold faces. Keep the complete [font license](graphics/ui_font_license.txt) alongside the application. The upstream notice covers Bitstream Vera, DejaVu changes and Arev glyphs. The optional atlas generator uses Pillow and FreeType while authoring. The kit omits the font source files and these authoring tools' binaries.
- The optional [Studio atlas](shaders/studio_font.bin) uses [Space Grotesk](graphics/space-grotesk-OFL.txt) (Copyright 2020 The Space Grotesk Project Authors) and [Anton](graphics/anton-OFL.txt) (Copyright 2020 The Anton Project Authors). Both use the SIL Open Font License 1.1. Keep both linked notices with Studio. Standalone players omit this atlas.
- The editor uses the [Blood wordmark](graphics/blood_mark.h) from the language repository’s `docs/assets/blood.svg` under the Blood MIT license below.
- Blood 0.0.26 supplies the compiler, runtime and standard library. Compiler bundles keep its original archive, including `LICENSE`, `THIRD-PARTY-NOTICES.md` and `UNICODE-LICENSE.txt`. The Blood MIT notice follows below. For redistribution of an application review which runtime or standard-library components ship, and carry the additional notices from the pinned compiler as appropriate.
- SDL3 (Simple DirectMedia Layer, zlib license) and the platform OpenGL implementation are system dependencies. This kit does not bundle their libraries. Consult their installed release notices before shipping copies. The [SDL license](https://github.com/libsdl-org/SDL/blob/main/LICENSE.txt) is maintained upstream.

## Sample models and content

Every model in the kit is made by a script in the kit. No downloaded model, no model from another project and no image generator took part. [tools/test_samples.py](tools/test_samples.py) runs the scripts again and compares the files byte by byte.

| Model | Made by |
| --- | --- |
| `models/lighthouse.glb` | [forge/lighthouse.blood](forge/lighthouse.blood): `./bin/forge NEW.glb --kind lighthouse` |
| `models/rowboat.glb` | [forge/rowboat.blood](forge/rowboat.blood): `./bin/forge NEW.glb --kind rowboat` |
| `models/lookout.glb` | [forge/tower.blood](forge/tower.blood): `./bin/forge NEW.glb` |
| `browser/samples/star.glb` | [browser/samples/star.py](browser/samples/star.py) |
| `browser/samples/orb.glb`, `browser/samples/paddle.glb` | [browser/samples/relay.py](browser/samples/relay.py) |
| `browser/samples/meridian.glb` | [browser/samples/observatory.py](browser/samples/observatory.py) |
| `browser/skin/fox.glb`, `browser/skin/keeper.glb` | [browser/skin/generate.mjs](browser/skin/generate.mjs), the second with `--keeper` |
| `browser/samples/fox-idle.glb` | [browser/skin/proxy.mjs](browser/skin/proxy.mjs), from `fox.glb` |
| `tools/rigs/tinker.glb`, `tools/rigs/ray.glb` | [tools/rigs/make.py](tools/rigs/make.py), in Blender |

Still open before external distribution: confirm the creator's terms for these samples and for models that people generate with the scripts.

Tempest generates its beacon, lookout, houses and lamps in the local Forge. Mara, repair stations and the fleet use original procedural geometry in Blood. Confirm the terms for the engine and generated assets before distributing a player.

Blank, Harbor, Circuit and Salvage projects copy the first two models. Each player lists the actual packaged model paths and digests in `REVIEW.json` for manual review. The scene player inherits whichever models the project references. Personal imports, model weights, project saves, checkpoints and recordings are excluded from the source manifest. For any public samples also review the original galaxy data and comparison harness described in the [README](README.md). Optional Blender, TripoSR, Python packages, OpenSSL, shader validators and FFmpeg are separate installations.

## stb_image MIT alternative

```
Copyright (c) 2017 Sean Barrett
Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies
of the Software, and to permit persons to whom the Software is furnished to do
so, subject to the following conditions:
The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.
THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

```

## Blood 0.0.26

```
MIT License

Copyright (c) 2026 Anomaly

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

```

## Proposed terms for original engine code

Draft for the creator's review only. This proposal has no effect until the creator chooses terms, identifies the rights holder and issues a license. Sample models, other content and third-party components require separate review. The MIT alternative for stb_image and the Blood notice above apply only to their respective components.

```
MIT License

Copyright (c) [year] [Parallax rights holder]

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
