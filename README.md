# GaggiMate flasher

**[Open the flasher](https://xaviergmail.github.io/gaggimate/)** to install [GaggiMate](https://github.com/jniebuhr/gaggimate) firmware over USB, straight from your browser. It offers:

- **Stable** and **Nightly**, unchanged copies of the [official releases](https://github.com/jniebuhr/gaggimate/releases)
- **Previews**, one for each branch of this fork that has changes the official code doesn't have yet

This branch only holds the flasher. The firmware is on [`master`](https://github.com/xaviergmail/gaggimate/tree/master), a copy of the official code, and on the preview branches.

## How it stays up to date

[`flasher.yml`](.github/workflows/flasher.yml) checks what should be on the site and publishes it again if anything changed. It runs:

- when someone pushes to a branch or deletes one
- once an hour, for new official releases and nightly builds
- when you start it by hand from the Actions tab, which always publishes

All three need `flasher` to be the default branch. If publishing fails, the next hourly check tries again.

GitHub turns the hourly check off after 60 days without any activity in the repository. The Actions tab has a button to turn it back on.

A branch gets a preview when it's ahead of the official `master`, and loses it when it's merged there or deleted. A new preview takes about six minutes to appear, most of it the build. If a branch doesn't build, the site says so and links to the log.

## Working on the site

The page is in [`site`](site), and [`flasher.py`](flasher.py) puts the builds next to it. To try it with only the official builds, you need Node.js, Python and the [GitHub CLI](https://cli.github.com):

```sh
npm ci --ignore-scripts
PREVIEWS='[]' ./flasher.py site previews _site
python3 -m http.server --directory _site
```

GaggiMate is made by jniebuhr and contributors and licensed under [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
