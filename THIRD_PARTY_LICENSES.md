# Licensing and third-party notices

Parallax in Blood is released under the [MIT license](LICENSE). The text below also accompanies exported players. External code, the UI font and the website typefaces retain their own notices.

## Included code and resources

- [stb_image v2.30](graphics/stb_image.h) decodes PNG and JPEG. The unmodified header is from [nothings/stb at f056911](https://github.com/nothings/stb/blob/f0569113c93ad095470c54bf34a17b36646bbbb5/stb_image.h), SHA-256 `594c2fe35d49488b4382dbfaec8f98366defca819d916ac95becf3e75f4200b3`. The header contains the upstream dual license. Its MIT alternative is reproduced below for compiled players.
- The generated [UI atlas](shaders/ui_font.bin) and [Welcome title](shaders/title.bin) use DejaVu Sans and DejaVu Sans Mono, including bold faces. Keep the complete [font license](graphics/ui_font_license.txt) alongside the application. The upstream notice covers Bitstream Vera, DejaVu changes and Arev glyphs. The optional atlas generator uses Pillow and FreeType while authoring. The kit omits the font source files and these authoring tools' binaries.
- Blood 0.0.24 supplies the compiler, runtime and standard library. Compiler bundles keep its original archive, including `LICENSE`, `THIRD-PARTY-NOTICES.md` and `UNICODE-LICENSE.txt`. The Blood MIT notice follows below. For redistribution of an application review which runtime or standard-library components ship, and carry the additional notices from the pinned compiler as appropriate.
- SDL3 (Simple DirectMedia Layer, zlib license) and the platform OpenGL implementation are system dependencies. This kit does not bundle their libraries. Consult their installed release notices before shipping copies. The [SDL license](https://github.com/libsdl-org/SDL/blob/main/LICENSE.txt) is maintained upstream.

## Artwork, samples and website

The [Blood wordmark](https://github.com/anomalyco/blood/blob/v0.0.24/docs/assets/blood.svg) is copyright © 2026 Anomaly and distributed under the [Blood MIT license](#blood-0024) reproduced below. The Hub and editor use a 306 × 87 pixel rasterization embedded in [graphics/blood_mark.h](graphics/blood_mark.h), produced with `rsvg-convert -w 306`. The website distributes the unchanged SVG alongside the [upstream notice](https://parallaxinblood.com/media/blood-LICENSE.txt). Parallax in Blood is an independent project.

All three example models in this distribution are procedural Parallax Forge assets, licensed under MIT with the source. To regenerate in a fresh empty directory, run these commands from the project root after `make all`.

```sh
mkdir -p bin/rebuilt
./bin/forge bin/rebuilt/lighthouse.glb --kind beacon --seed 573
./bin/forge bin/rebuilt/lookout.glb --kind lookout --seed 42 --stories 3
./bin/forge bin/rebuilt/rowboat.glb --kind rowboat --seed 42
```

The [grid generator](tools/grid_primitives.py) creates five original primitive GLBs for blank construction projects. These starter assets use the same MIT license as Parallax. Tempest generates six models on project creation. The project includes original gameplay footage, captures and synthesized game effects.

The README and the [current website](https://parallaxinblood.com/notices/) use the Split Sun campaign illustration, the Blood wordmark and captures of a development build of Parallax Studio. [Anton](https://parallaxinblood.com/fonts/anton-OFL.txt) and [Space Grotesk](https://parallaxinblood.com/fonts/space-grotesk-OFL.txt) are distributed under the SIL Open Font License.

The earlier website in `site/` uses [DM Sans](https://github.com/google/fonts/tree/main/ofl/dmsans) and [Instrument Serif](https://github.com/google/fonts/tree/main/ofl/instrumentserif), with the SIL Open Font License texts alongside them in the website directory. Both website directories are separate from player exports and the engine source kit.

Review the rights to any assets you import before distributing your own project. Exported players inventory actual files in `REVIEW.json`.

## Parallax in Blood

```
MIT License

Copyright (c) 2026 L0nE-F0x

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

## Blood 0.0.24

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
