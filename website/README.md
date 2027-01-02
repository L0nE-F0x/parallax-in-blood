# Parallax website

Netlify builds this directory on pushes to `main` and serves only `website/dist` at [parallaxinblood.com](https://parallaxinblood.com/). The earlier `site/` directory is preserved for reference.

## Local preview

Run these commands from this directory with Python 3.11 or newer.

```sh
python3 -IB tools/campaign/build.py
python3 -IB tools/campaign/verify.py
python3 -m http.server 8000 --bind 127.0.0.1 --directory dist
```

Edit the pages in `campaign/content`, shared markup in `campaign/layout.html`, and sharing copy in `campaign/cards.json`. The JPEGs in `campaign/assets` include the text that appears on each card. Update those images when changing their headlines. The two font licenses and the Blood artwork license ship with the website.

## Downloads

Parallax Studio Beta 4 is the current standalone Linux x86-64 release. Beta 1, Beta 2 and Beta 3 stay at their own addresses. Each versioned directory in `campaign/releases` contains the signed release manifest, signature, application archive, installer and two matching setup actions. The static builder verifies these before copying them and embedding the exact prompt and command on the homepage. Keep published releases immutable. Stage each new version under its own path, verify it at that address, and update the reviewed pins and guide together.

The source kit and corresponding reference pages under `archive/site` are pinned together. The site build checks the archive digest, reads the Blood version from its `workspace.blood` and verifies the compiler links on both setup pages. Keep this kit consistent with the Linux instructions and reference material. The Meridian ZIP contains a starting scene, and the screenshots show a scripted walkthrough in a newer Studio build.

When Blood releases a new compiler, test the engine and project tools before changing any pin. Compare the repository workspace, the website source archive and the Studio package’s `BUILD.json` separately. Update the version table in the root README with each tested change. Verify any new app download against the signed release and checksums before making it the primary action.
