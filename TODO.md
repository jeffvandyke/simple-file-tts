# TODO

Where things stand (2026-12-06): v0.1.0 is on GitHub (`master`) and CI passes on Linux, macOS
and Windows, including the real voice through the plugin from a fresh machine. Neovim users
install it straight from GitHub (lazy.nvim clones it and runs `uv sync --frozen`), so it is
usable now. It is not on PyPI and has no tag yet; that only matters for `sftts` on the command
line without a checkout.

## 1. Push my dotfiles (from the Mac or here)

Dotfiles commit `nvim: add simple-file-tts` installs the plugin from GitHub (no `dev = true`)
and pins it in `lazy-lock.json`. It's committed but not pushed. `:checkhealth simple-file-tts`
passed with it on Linux.

- [ ] Push the dotfiles, then on the Mac pull and run `:Lazy sync`, then
      `:checkhealth simple-file-tts`. This is the first real Apple Silicon run outside CI.

## 2. Later: PyPI release, for command-line users

Not needed for the plugin. Each step is public, so check the previous one worked first.

- [ ] Create the `pypi` environment that the release workflow publishes from:
      `gh api -X PUT repos/jeffvandyke/simple-file-tts/environments/pypi`
- [ ] On pypi.org, under [Publishing](https://pypi.org/manage/account/publishing/), add a pending
      trusted publisher: project `simple-file-tts`, owner `jeffvandyke`, repository
      `simple-file-tts`, workflow `release.yml`, environment `pypi`.
- [ ] Tag and push: `git tag v0.1.0 && git push origin v0.1.0`. The release workflow runs CI,
      checks the tag matches `pyproject.toml`, publishes to PyPI and creates the GitHub release.
      macOS jobs sometimes fail in `brew update` inside `rhysd/action-setup-vim` (a runner
      problem, not ours): `gh run rerun --failed` resumes the release. If it keeps happening,
      install Neovim on macOS from the release tarball instead.
- [ ] Put README's terminal install back to `uv tool install simple-file-tts` (it installs from
      GitHub until then).
- [ ] Check the release from a clean install: `uv tool install simple-file-tts`, then
      `sftts --check` and `sftts README.md`.

Small fixes from the pre-release review, worth doing before the tag:

- [ ] Add `espeakng-loader` to `dependencies`; it's imported directly but only arrives through
      kokoro-onnx.
- [ ] Split `release.yml` into a build job and a publish job, with `enable-cache: false` in
      publish, so the job holding the PyPI token runs no project code or cache.
- [ ] Never upload `dist/` by hand; it may be stale. The workflow builds its own.

## 3. After the release

- [ ] Mark step 4 done in ARCHITECTURE.md's build plan.
- [ ] Delete `spike/`. ARCHITECTURE.md links to `spike/RESULTS.md` for the measurements, so
      point those links at the file in the `v0.1.0` tag instead.
- [ ] Get reports from real macOS and Windows users (`sftts --check` output, and whether the
      terminal player's keys work). CI covers the voice on all three, but sound and keys have
      only run on Linux.
- [ ] Find someone with an old laptop or a Raspberry Pi to run `spike/bench.py` (risk 1 in
      ARCHITECTURE.md). Once `spike/` is deleted, it's still in the `v0.1.0` tag.
- [ ] Delete this file once it's empty.

## Housekeeping

- [ ] Local branch `backup/pre-rewrite` holds the history from before personal paths were
      scrubbed from TODO.md. Once happy with `master`: `git branch -D backup/pre-rewrite` and
      `git update-ref -d refs/original/refs/heads/master`.

Ideas for later versions are in ARCHITECTURE.md under "Not in v1".
