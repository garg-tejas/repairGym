# RepairGym

Does the code released with recent machine learning papers install? RepairGym measures that in
disposable [E2B](https://e2b.dev) sandboxes, and turns the failures into an environment where an
LLM agent tries to repair them.

Write-up: [Does the code released with ML papers still install?](https://www.tejasgarg.in/blog/repairgym/)

## Results

Run on 25 December 2026. "Random" is a uniform sample of the cs.LG and cs.CL submissions of one
month. "Popular" is the 35 most upvoted
[Hugging Face Daily Papers](https://huggingface.co/papers) of each month from May to October; it is
not representative of anything but itself. The groups are reported apart.

![Share of repositories with an install file whose dependencies installed, by group](results/charts/install.svg)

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
- **Repository matches.** In a check of 40 matches found by search, 10 per group, 32 were the
  authors' own code. The rest were third-party implementations, project pages, or repositories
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
its own sandbox, a `try_recipe` tool that runs the check there, optionally an Exa search tool, and
a limited number of steps. It finishes by submitting a **recipe**, not a patch:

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
- the repository's own package must be installed, and its modules must import from the checkout;
- an index package that only shares a dependency's name fails the check: a short list of known
  cases, and any dependency whose pinned version lies outside every release PyPI has under that
  name.

Known gaps: the last guard is a heuristic. An unrelated project that is not on the list and is
unpinned, or whose releases span the pinned version, still passes. A recipe may also replace the
versions the authors pinned. Recipes, pins and installed versions are recorded with each episode.
Failures that need a source change cannot be repaired.

### Repair results

Seven models were each run three times without search, on the same 50 tasks with 15 steps per
episode and the same grading, on 27 December 2026.

Tasks: of the 122 failures in the audits above, 28 were left out beforehand because no recipe could
fix them (11 with an install file that cannot be parsed, 6 with missing files or broken packaging
metadata, 4 with a rejected package layout, 4 that need a GPU, 2 where a dependency shadows the
repository's own module, 1 that imports a module it does not ship). Of the remaining 94, 50 were
drawn at random and all of them still failed without a recipe
([`selection.json`](results/repair/selection.json)). The rules are
[`tasks.py`](src/repairgym/tasks.py).

A passing repair means that the standard check passed. It can still move a version the authors
pinned, or import nothing at all, so passing repairs are also graded offline at three further
levels. Each level includes the ones before it:

- **identity**: every declared or added dependency taken from an index was reviewed as the project
  the repository means, not only as a name that matches. PyPI's description of each is in
  [`evidence.json`](results/repeats/evidence.json).
- **declared limits**: every version limit in the installed files still holds, exact pins and ranges
  alike. CUDA labels such as `+cu121` are ignored, since the check installs CPU builds. A pin to a
  release that does not exist may move within its minor version.
- **imports**: the repository has a package of its own and it imports. Every repair in these runs
  that stops just short of this level is of a repository with no package of its own.

A repair that stops early is not shown to be wrong: moving a version may have been the only way to
install, and that is not tested. No level shows that the code still produces the paper's results:
no experiment was run.

Two repositories passed an early version of the check only because an unrelated PyPI project with the
same name was installed ([`clip`](https://pypi.org/project/clip/), a clipboard manager, for OpenAI CLIP,
and [`pymo`](https://pypi.org/project/pymo/), MongoDB instrumentation, for a motion capture
library), which is why the check guards against it. The audits above used an earlier check; of their
passing repositories only one declares a listed name, and it takes it from GitHub.

Each cell is the mean number of tasks repaired out of 50, with the lowest and highest run. The
rows marked "no model" are fixed scripts, run once, described below the table.

![Mean and range of repaired tasks over three runs](results/charts/repeats.svg)

| Model (provider, weights) | Check passes | + identity | + declared limits | + imports |
| --- | --- | --- | --- | --- |
| GPT-6 Luna (OpenAI) | 28.3 (28 to 29) | 28.3 (28 to 29) | 17.3 (16 to 18) | 10.7 (10 to 11) |
| Claude Haiku 5.5 (Anthropic) | 27.3 (27 to 28) | 27.3 (27 to 28) | 18.0 (18 to 18) | 11.0 (11 to 11) |
| DeepSeek-V4.1-Flash (wafer, mxfp4) | 26.7 (26 to 27) | 26.7 (26 to 27) | 17.0 (17 to 17) | 10.0 (10 to 10) |
| MiniMax-M3.1-Flash (modelrun, fp4) | 25.0 (24 to 26) | 25.0 (24 to 26) | 16.7 (15 to 19) | 10.3 (9 to 11) |
| INTELLECT-4 (primeintellect, mxfp8) | 23.3 (22 to 25) | 23.3 (22 to 25) | 16.7 (16 to 18) | 9.7 (9 to 11) |
| Qwen4-35B-A3B (coreweave, bf16) | 23.3 (22 to 24) | 23.3 (22 to 24) | 15.7 (15 to 16) | 8.3 (7 to 9) |
| gpt-oss-120b (crusoe, bf16) | 18.0 (17 to 19) | 18.0 (17 to 19) | 6.3 (5 to 8) | 3.3 (3 to 4) |
| No model: `no-limits` | 13 | 13 | 0 | 0 |
| No model: `no-exact-pins` | 11 | 11 | 0 | 0 |
| No model: `commit-date` | 3 | 3 | 3 | 3 |
| No model: `paper-date` | 3 | 3 | 3 | 1 |
| No model: `as-is` | 0 | 0 | 0 | 0 |
| No model: any of the five | 16 | 16 | 5 | 3 |

- **GPT-6 Luna passed the check most often**, with Claude Haiku 5.5 and DeepSeek within two tasks
  of it. On "declared limits" and "imports" Haiku is highest, Luna and DeepSeek within one task.
  Differences this small on 50 tasks and three runs do not establish a ranking.
- gpt-oss is behind the others at every level, most at "declared limits": many of its passes moved
  a declared version.
- Any model in any run passed 29 of the 50 tasks: 21 within declared limits, 12 with the
  repository's own package importing.

#### Without a model

How much of this needs a model? [`baselines.py`](src/repairgym/baselines.py) gives each task one
recipe by a fixed rule, graded like a submitted one, with the same time limits, in December 2026.
The recipes were written to [`plan.jsonl`](results/baselines/plan.jsonl) before any was run.

- `as-is`: no change. A control, since the tasks were chosen for failing this way.
- `no-exact-pins`: every `==` pin on a declared dependency removed, other limits kept.
- `no-limits`: every version limit on a declared dependency removed.
- `commit-date` and `paper-date`: nothing uploaded after the task's commit, or after the paper
  appeared on arXiv; Python from the repository's pin, else the newest that was a year old then.

No script passes the check as often as any model: the best, `no-limits`, passes 13 tasks against
18.0 for gpt-oss and 28.3 for Luna. It does so by giving up the authors' versions, and none of its
passes keeps the declared limits. The dated scripts keep them but pass only 3; on "imports",
`commit-date` (3) is level with gpt-oss's lowest run. Every task a script passed was also passed by
some model, at every level. Models in any run passed 13 tasks that no script did, and 16 within the
declared limits.

This is a floor, not the best a script can do. `--exclude-newer` also ignores files with no upload
date, and the PyTorch index dates nothing before 7 October 2023, so earlier dates take PyTorch from
PyPI, where `+cu` pins do not resolve. In 9 of `commit-date`'s 43 failed installs a pinned package
had no build for the chosen Python. Scripts that combine these rules, or choose Python from the pins, were not tried.
([report](results/baselines/report.md), 1.6 sandbox hours, no model cost)

#### The harness

The harness in these runs:

- The tool definitions spell out the fields of a recipe and say that each command runs in a new
  shell with a time limit.
- The last step is kept for `submit`, and the instructions say so.
- Long output keeps its start and its end, with the cut marked.
- `try_recipe` may run for 1,500 seconds, and what an unfinished check leaves running is stopped.
- A reply cut off at the output limit is reported to the model as such.

Settings: every model is asked for `medium` reasoning effort and at most 8,192 output tokens per
call, reasoning included. Open models go through the Hugging Face router with the provider pinned,
at temperature 1; GPT-6 Luna through OpenAI's Responses API; Claude Haiku 5.5 through Anthropic's
Messages API with adaptive thinking and prompt caching. `top_p` is each provider's default, and the
providers serve different quantisations. Sending an effort does not mean a provider uses it in the
same way: it visibly changed the amount of reasoning for gpt-oss, Luna and INTELLECT-4, and was not
shown to for DeepSeek, MiniMax or Haiku; Qwen4 was tried at `low` and `high` once each.

Every task has a scored episode. Attempts stopped by the infrastructure (exhausted credit, dropped
connections, sandbox faults) were run again from the start and are kept in
[`errors.jsonl`](results/repeats/errors.jsonl). A command stream that stops answering without
ending is given up on 120 seconds after the command's time limit and counted as a sandbox fault,
never as a failed repair. Some processes with such a stream were killed from outside; their unfinished
episodes left no record, and those tasks were run again. Raw replies and finish reasons are in
[`raw.jsonl.gz`](results/repeats/raw.jsonl.gz).

What to keep in mind when reading the numbers:

- 90 of MiniMax's 1,807 replies (5%) stopped at the output cap, 89 of them empty.
- gpt-oss submitted or had graded 124 recipes of 150. Eleven of those were written as text in its
  last reply and graded when the steps ran out; none passed.
- MOFDiff's build can run out of memory in the 4 GB sandbox.
- No recipe submitted more than once on a task was graded both pass and fail (61 such recipes).

Per run figures and costs: [`report.md`](results/repeats/report.md).

## Use it as an environment

The environment is packaged for [OpenEnv](https://github.com/huggingface/OpenEnv) 1.2
([`openenv.yaml`](openenv.yaml), [`server/`](server)), with the 50 tasks inside. An episode runs in
E2B sandboxes, so it needs your own `E2B_API_KEY` and the sandbox template, built once.

```bash
pip install "repairgym[openenv] @ git+https://github.com/garg-tejas/repairGym"
E2B_API_KEY=... repairgym template              # once per E2B account

# from a clone of this repository
pip install -e ".[openenv]"
E2B_API_KEY=... uvicorn server.app:app --port 8000
# or
docker build -f server/Dockerfile -t repairgym .
docker run -p 8000:8000 -e E2B_API_KEY repairgym
```

```python
from repairgym.client import RepairGymEnv
from repairgym.openenv_env import RepairAction

with RepairGymEnv(base_url="http://localhost:8000", message_timeout_s=3000).sync() as env:
    env.reset(task_id="mengdi-li/vanilla-RLAIF-pipeline")  # or seed=0 to 49
    env.step(RepairAction(tool="shell", command="cat /tmp/task/requirements.txt"))
    result = env.step(
        RepairAction(tool="submit", recipe={"overrides": ["transformers==4.48.0", "trl==0.13.0"]})
    )
    print(result.reward, result.observation.metadata)
```

| Server variable | Meaning |
| --- | --- |
| `REPAIRGYM_STRICT=1` | reward only repairs that reach "declared limits" (default: the check) |
| `REPAIRGYM_MAX_SESSIONS` | concurrent episodes, each with its own paid sandbox (default 1) |
| `REPAIRGYM_MAX_STEPS`, `REPAIRGYM_TEMPLATE` | step budget, sandbox template name |
| `EXA_API_KEY` | enables the search tool |

In strict mode a dependency that is not in the reviewed list earns no reward, even if it is the
right one. The server, client and image are tested with a fake sandbox; no episode has been run
through OpenEnv against real E2B sandboxes.

## Results site

[`docs/`](docs) is a static page that lists the tasks and every attempt: failing log, tool calls,
recipe and grades. Tool output and the models' prose are left out, because they quote third-party
READMEs and search results.

```bash
python -m http.server -d docs 8080      # preview at http://localhost:8080
repairgym site --dir results/repair     # rebuild after the results change (reads results/repeats)
```

To publish it with GitHub Pages: Settings, Pages, "Deploy from a branch", branch `main`, folder
`/docs`.

## Usage

Python 3.11 or later.

```bash
uv venv && source .venv/bin/activate
uv pip install -e .         # add [openenv] for the server and client, [dev] for tests
export E2B_API_KEY=... EXA_API_KEY=...

repairgym template          # once: builds the 4 GiB sandbox template
repairgym collect --dir runs/oct --start 2026-10-01 --end 2026-10-31 --count 500
repairgym resolve --dir runs/oct
repairgym audit   --dir runs/oct
repairgym report  --dir runs/oct

repairgym collect-popular --dir runs/popular --months 2026-09 2026-10   # then resolve, audit
repairgym compare runs/oct runs/popular --out runs/comparison.md

export HF_TOKEN=...         # Hugging Face Inference Providers
repairgym tasks   --dir runs/repair runs/oct runs/popular --count 50
repairgym repair  --dir runs/repair --models <model id>[:provider] ... \
    --max-model-usd 5 --max-search-usd 3 --max-sandbox-usd 5   # with and without search
repairgym regrade --dir runs/repair   # grade passing recipes again after changing the check
repairgym grade   --dir runs/repair --collect  # stricter grades; review new packages
repairgym repair  --dir runs/repeats --tasks runs/repair/tasks.jsonl --models <id> ... \
    --no-search --run 2              # an extra run; <id>:openai and <id>:anthropic use those APIs
repairgym repeats --base runs/repair --dir runs/repeats --collect   # mean and range over runs
repairgym baselines --dir runs/baselines --collect   # fixed scripts on the tasks, no model
repairgym charts  --results results   # redraw the charts in this file
```

`pytest` runs without network access or keys.

## Related work

Automated environment setup is an existing research area; see for example
[EnvBench](https://arxiv.org/abs/2503.14443) and [SetupBench](https://arxiv.org/abs/2507.09063).
[arXiv:2612.23016](https://arxiv.org/abs/2612.23016) includes a sandboxed execution audit of code
released with biomedical ML papers. RepairGym is an independent, small implementation aimed at
recent cs.LG / cs.CL papers.
