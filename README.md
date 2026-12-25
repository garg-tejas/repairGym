# RepairGym

Does the code released with recent machine learning papers install? RepairGym measures that in
disposable [E2B](https://e2b.dev) sandboxes, and turns the failures into an environment where an
LLM agent tries to repair them.

## Pilot results

500 papers were sampled at random from the 9,465 cs.LG / cs.CL submissions of October 2026. They
were looked up in sample order until 22 had a verified repository, which took 96 papers. Each
repository was then installed and imported once, on 25 December 2026.

| Outcome | Repositories |
| --- | --- |
| Package imports | 9 |
| Dependencies install, no package of its own to import | 8 |
| No install file | 4 |
| Install fails | 1 |

Dependencies installed for 17 of 22 repositories (95% Wilson interval 57% to 90%). All 9 that
ship a package could import it (70% to 100%). This is a pilot: the intervals are wide, and one
failure is not enough to say anything about repair. Raw records and the full report are in
[`results/pilot`](results/pilot).

## How it works

1. **collect**: a uniform random sample of cs.LG / cs.CL papers from a date window (arXiv API).
2. **resolve**: GitHub links in the abstract or comment first, then an [Exa](https://exa.ai)
   search. A repository counts only if the top of its README names the arXiv id or the title. For
   links given by the authors, the method name from a `Name: subtitle` title in both the
   repository name and the README also counts. Paper lists and self-declared unofficial
   reimplementations are rejected.
3. **audit**: in a fresh sandbox, shallow clone, install into a new virtual environment with `uv`,
   then import. The outcome is the furthest point reached: `clone_failed`, `no_install_file`,
   `conda_only`, `install_failed`, `import_failed`, `deps_installed` or `imports`. Failures carry a
   reason taken from the log.
4. **report**: counts with 95% Wilson intervals.

Every stage appends to JSON Lines files and skips what is already there, so an interrupted run
continues where it stopped. Sandbox or API errors are recorded as `infra_error`, retried on the
next run and left out of the counts.

## What the numbers do and do not mean

- No GPU. Sandboxes have 2 vCPUs, 4 GiB of RAM and about 10 GB of free disk. PyTorch is taken from
  the CPU index, so a pin to a CUDA build fails here although it may work on a GPU machine.
- Only install files at the repository root are used: `requirements.txt` (or other non-development
  `requirements*.txt`), `pyproject.toml`, `setup.py`. Conda is not used; from `environment.yml`
  only the `pip:` section is read, and only when there is nothing else to install.
- README instructions are not followed. Packages are installed with `pip install -e .` semantics,
  and every configured index is considered, as pip does.
- Python 3.11 unless the repository pins or requires another version.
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
