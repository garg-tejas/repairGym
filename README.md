# RepairGym

Does the code released with recent machine learning papers install? RepairGym measures that in
disposable [E2B](https://e2b.dev) sandboxes, and turns the failures into an environment where an
LLM agent tries to repair them.

## Results

Run on 25 December 2026. "Random" is a uniform sample of the cs.LG and cs.CL submissions of one
month. "Popular" is the 35 most upvoted
[Hugging Face Daily Papers](https://huggingface.co/papers) of each month from May to October; it is
not representative of anything but itself. The groups are reported apart.

| | random, Oct 2026 | random, Oct 2023 | popular, 2026 | popular, 2023 |
| --- | --- | --- | --- | --- |
| Papers looked up | 300 | 300 | 210 | 210 |
| Verified repository | 76 (25%) | 149 (50%) | 162 (77%) | 147 (70%) |
| Repositories with no install file | 18% | 49% | 37% | 32% |
| **Dependencies install, given an install file** | **53/62 (85%)** | **36/75 (48%)** | **79/100 (79%)** | **59/100 (59%)** |
| 95% Wilson interval | 75 to 92% | 37 to 59% | 70 to 86% | 49 to 68% |
| Same, author-linked repositories only | 29/31 (94%) | 13/27 (48%) | 24/29 (83%) | 21/36 (58%) |
| Package imports, given a package that installed | 27/27 | 5/8 | 58/60 | 17/24 |

- **About half of the 2023 code with an install file does not install today.** In the random
  samples that is 52% of repositories, against 15% for 2026. The gap stays when only author-linked
  repositories are counted.
- **Among repositories with an install file, popularity shows no clear effect.** Popular and random
  papers of the same year have overlapping intervals on the bold row. Popular papers are far more
  likely to have a repository.
- The popular 2023 and popular 2026 intervals are apart on the bold row, but overlap when only
  author-linked repositories are counted.
- These are installs made in December 2026, not at publication time, so age mixes what the authors
  shipped with how the packages around it have moved since.

Full tables with all intervals: [`results/comparison.md`](results/comparison.md).

### How far to trust them

- **Failures against pip.** A random sample of failed installs was repeated with `pip` instead of
  `uv`: all 22 that are still in the data failed with pip as well
  ([`results/pip_check.jsonl`](results/pip_check.jsonl)). The reasons are not always identical.
- **Repository matches.** I read the READMEs of 40 matches found by search, 10 per group: 32 were
  the authors' own code. The rest were third-party implementations, project pages, or repositories
  that only cite the paper ([`results/match_check.jsonl`](results/match_check.jsonl)). That is why
  the author-linked rows are shown.
- **Rules were adjusted while looking at these data.** Faults in the checker that produced false
  failures (and search matches that were plainly third-party) were fixed and the affected steps run
  again. There is no untouched hold-out sample.
- Of 122 failed installs or imports, 9 are pins to packages with no build for the Python version
  used and 4 need a GPU. Both come from this setup as much as from the repository.

## How it works

1. **collect**: a uniform random sample of cs.LG / cs.CL papers from a date window (arXiv API).
   **collect-popular** instead takes the most upvoted Hugging Face Daily Papers of given months.
2. **resolve**: GitHub links in the abstract or comment first, then an [Exa](https://exa.ai)
   search. A repository counts only if the top of its README names the arXiv id or the title. For
   links given by the authors, the method name from a `Name: subtitle` title in both the
   repository name and the README also counts. Paper lists and self-declared unofficial
   reimplementations are rejected, and search results also when they look third-party.
3. **audit**: in a fresh sandbox, shallow clone, install into a new virtual environment with `uv`,
   then import. The outcome is the furthest point reached: `clone_failed`, `no_install_file`,
   `conda_only`, `install_failed`, `import_failed`, `deps_installed` or `imports`. Failures carry a
   reason taken from the log.
4. **report** and **compare**: counts with 95% Wilson intervals, per run and side by side.

Every stage appends to JSON Lines files and skips what is already there, so an interrupted run
continues where it stopped. Sandbox or API errors are recorded as `infra_error`, retried on the
next run and left out of the counts.

## What the numbers do and do not mean

- No GPU. Sandboxes have 2 vCPUs, 4 GiB of RAM and about 20 GB of free disk. PyTorch is taken from
  the CPU index; if that index cannot serve a pin, the install is tried again without it.
- Only install files at the repository root are used: `requirements.txt` (or other non-development
  `requirements*.txt`), `pyproject.toml`, `setup.py`. Conda is not used; from `environment.yml`
  only the `pip:` section is read, and only when there is nothing else to install.
- README instructions are not followed. Packages are installed with `pip install -e .` semantics,
  and every configured index is considered, as pip does. Submodules are fetched, `-e git+` lines
  are installed non-editable, and a repository's own `uv` settings are dropped if they block the
  install.
- Python 3.11 unless the repository pins or requires another version (3.8 at the oldest).
- "Imports" means the top-level modules import. It does not mean any experiment runs.
- Repository verification is a heuristic. It misses repositories whose README does not identify
  the paper, and it cannot prove that a repository is the authors' own.

## Repair environment

A task is a repository that ended in `install_failed` or `import_failed`. The agent gets a shell in
its own sandbox, optionally an Exa search tool, and a limited number of steps. It finishes by
submitting a **recipe**, not a patch:

```json
{"python": "3.10", "apt": ["libssl-dev"], "pre_install": ["setuptools<70"],
 "overrides": ["numpy<2"], "extra": ["einops"], "no_build_isolation": true}
```

The reward is 1 only if the standard check passes in a **fresh** sandbox, at the same commit, with
that recipe. Guards against reaching the reward without repairing anything:

- nothing from the agent's sandbox reaches the grader, so editing files or writing a stub there has
  no effect;
- recipes accept PyPI names with version limits only: no URLs, paths, environment markers or
  installer options;
- every dependency the repository declares must still be installed, at whatever version;
- the repository's own package must be installed, and its modules must import from the checkout.

Known gaps: a recipe may pin a dependency to a much older release than the authors intended, which
matters most where there is no package to import; and a package from PyPI could in principle alter
the import system. Recipes are recorded with each episode so they can be inspected. Failures that
need a source change cannot be repaired.

**Status:** reset, shell, search, submit and grading were run against real sandboxes with a
scripted stand-in for the model. No real model has been run, so there are no repair results and no
with/without search comparison yet. The OpenEnv adapter
([`openenv_env.py`](src/repairgym/openenv_env.py)) is tested with a fake sandbox only, and has not
been served over HTTP.

## Usage

Python 3.11 or later.

```bash
uv venv && source .venv/bin/activate
uv pip install -e .         # add [openenv] for the OpenEnv adapter, [dev] for tests
export E2B_API_KEY=... EXA_API_KEY=...

repairgym template          # once: builds the 4 GiB sandbox template
repairgym collect --dir runs/oct --start 2026-10-01 --end 2026-10-31 --count 500
repairgym resolve --dir runs/oct
repairgym audit   --dir runs/oct
repairgym report  --dir runs/oct

repairgym collect-popular --dir runs/popular --months 2026-09 2026-10   # then resolve, audit
repairgym compare runs/oct runs/popular --out runs/comparison.md

export HF_TOKEN=...         # Hugging Face Inference Providers
repairgym repair  --dir runs/oct --model <model id> --search
repairgym repair  --dir runs/oct --model <model id> --no-search
repairgym report  --dir runs/oct
```

`pytest` runs without network access or keys.

## Related work

Automated environment setup is an existing research area; see for example
[EnvBench](https://arxiv.org/abs/2503.14443) and [SetupBench](https://arxiv.org/abs/2507.09063).
[arXiv:2612.23016](https://arxiv.org/abs/2612.23016) includes a sandboxed execution audit of code
released with biomedical ML papers. RepairGym is an independent, small implementation aimed at
recent cs.LG / cs.CL papers.
