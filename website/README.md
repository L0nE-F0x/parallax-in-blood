# Parallax website

Netlify builds this directory on pushes to `main` and serves only `website/dist` at [parallaxinblood.com](https://parallaxinblood.com/). The repository’s older `site/` directory remains for links in the engine documentation.

## Local preview

Run these commands from this directory with Python 3.11 or newer.

```sh
python3 -IB tools/campaign/build.py
python3 -IB tools/campaign/verify.py
python3 -m http.server 8000 --bind 127.0.0.1 --directory dist
```

Edit the pages in `campaign/content`, shared markup in `campaign/layout.html`, and sharing copy in `campaign/cards.json`. The JPEGs in `campaign/assets` include the text that appears on each card. Update those images when changing their headlines. The two font licenses and the Blood artwork license ship with the website.

## Downloads

The source kit and corresponding reference pages under `archive/site` are pinned together. The site build checks the archive digest before publishing. Keep this kit consistent with the Linux instructions and reference material. The Meridian ZIP contains a starting scene, and the screenshots show a scripted walkthrough in a newer Studio build.

A website deploy does not create a Studio release. Verify any new app download against the published release and checksums before making it the primary action.
