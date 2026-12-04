# TODO

Where things stand (2026-10-19): v0.1.0 is built, tested and committed on `master`, but not yet
published. The repo has no remote yet. Build plan step 4 in [ARCHITECTURE.md](ARCHITECTURE.md)
has the background.

## 1. Publish v0.1.0

In order. Each step is public, so check the previous one worked first.

- [x] Create the GitHub repo and push `master`:
      `gh repo create jeffvandyke/simple-file-tts --public --source . --remote origin --push`
- [x] Watch CI pass on Linux, macOS and Windows (`gh run watch`). This is the first time the
      tests run on macOS and Windows, so fix whatever fails there before going on.
- [ ] Create the `pypi` environment that the release workflow publishes from:
      `gh api -X PUT repos/jeffvandyke/simple-file-tts/environments/pypi`
- [ ] On pypi.org, under [Publishing](https://pypi.org/manage/account/publishing/), add a pending
      trusted publisher: project `simple-file-tts`, owner `jeffvandyke`, repository
      `simple-file-tts`, workflow `release.yml`, environment `pypi`.
- [ ] Tag and push: `git tag v0.1.0 && git push origin v0.1.0`. The release workflow runs CI,
      checks the tag matches `pyproject.toml`, publishes to PyPI and creates the GitHub release.
- [ ] Check the release from a clean install: `uv tool install simple-file-tts`, then
      `sftts --check` and `sftts README.md`.

## 2. Switch my Neovim to the release

My Neovim config runs this checkout with `dev = true`. That change
is committed in my dotfiles as its own commit but deliberately not pushed:
`dev = true` breaks on machines without this checkout (e.g. the Mac).

- [ ] After publishing: delete the `dev = true` line, run `:Lazy sync`, then push the dotfiles
      commit.

## 3. After the release

- [ ] Mark step 4 done in ARCHITECTURE.md's build plan.
- [ ] Delete `spike/`. ARCHITECTURE.md links to `spike/RESULTS.md` for the measurements, so
      point those links at the file in the `v0.1.0` tag instead.
- [ ] Get reports from real macOS and Windows users (`sftts --check` output, and whether the
      terminal player's keys work). So far real speech, sound and keys have only run on Linux.
- [ ] Find someone with an old laptop or a Raspberry Pi to run `spike/bench.py` (risk 1 in
      ARCHITECTURE.md). Once `spike/` is deleted, it's still in the `v0.1.0` tag.
- [ ] Delete this file once it's empty.

Ideas for later versions are in ARCHITECTURE.md under "Not in v1".
