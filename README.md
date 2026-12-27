# RepairGym

Does the code released with recent machine learning papers install? RepairGym measures that in
disposable [E2B](https://e2b.dev) sandboxes, and turns the failures into an environment where an
LLM agent tries to repair them.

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

Three small models served through
[Hugging Face Inference Providers](https://huggingface.co/docs/inference-providers), each with and
without search, on the same 50 tasks, 15 steps and at most 2 searches per episode. One run per task
and arm, on 25 December 2026.

Tasks: of the 122 failures in the audits above, 28 were left out beforehand because no recipe could
fix them (11 with an install file that cannot be parsed, 6 with missing files or broken packaging
metadata, 4 with a rejected package layout, 4 that need a GPU, 2 where a dependency shadows the
repository's own module, 1 that imports a module it does not ship). Of the remaining 94, 50 were
drawn at random and all of them still failed without a recipe
([`selection.json`](results/repair/selection.json)). The rules are
[`tasks.py`](src/repairgym/tasks.py).

![Repaired tasks out of 50 for each model, with and without search](results/charts/repair.svg)

| Model (provider) | Search | Repaired (95% Wilson) | ...package imports | ...no exact pin changed |
| --- | --- | --- | --- | --- |
| [DeepSeek-V4.1-Flash](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash) (wafer) | no | 24/50 (35 to 61%) | 14 | 16 |
| | yes | 23/50 (33 to 60%) | 14 | 18 |
| [GLM-5.3-Flash](https://huggingface.co/zai-org/GLM-5.3-Flash) (wafer) | no | 21/50 (29 to 56%) | 10 | 15 |
| | yes | 22/50 (31 to 58%) | 13 | 17 |
| [Qwen3.5-9B](https://huggingface.co/Qwen/Qwen3.5-9B) (primeintellect) | no | 8/50 (8 to 29%) | 6 | 4 |
| | yes | 11/50 (13 to 35%) | 7 | 6 |

- **Search made no measurable difference.** Paired by task, the arm with search alone repaired 1,
  3 and 7 tasks, and the arm without it alone 2, 2 and 4. DeepSeek and GLM rarely chose to search
  (on 7 and 2 of 50 tasks), so for them this is hardly a test of search at all. Qwen searched on 35.
- At least one of the six arms repaired 25 of the 50 tasks. A repair that no arm found is not
  proof that none exists.
- Running out of steps without submitting was common (126 of 300 episodes), so these are results
  for a 15 step budget. In 16 unrewarded episodes `try_recipe` had reported a pass at some point,
  not counting the 4 reversed below.
- **Passing is not the same as working.** In the first grading, two repositories passed only by
  installing the wrong project: [`clip`](https://pypi.org/project/clip/) on PyPI is a clipboard
  manager, not OpenAI CLIP, and [`pymo`](https://pypi.org/project/pymo/) is MongoDB
  instrumentation, not a motion capture library. The check was then changed to catch this and all
  113 passing episodes were graded again in fresh sandboxes: 4 no longer pass, the other 109 do.
  The numbers here are after that. The audits above used the earlier check; of their passing
  repositories only one declares a listed name, and it takes it from GitHub.
- Many other repairs move off a pinned version, sometimes far (PyTorch 1.x to 2.x, for example).
  The last column counts repairs where no `==` pin in the installed files was changed, which
  includes repositories that pin nothing. Neither column shows that the code still produces the
  paper's results: no experiment was run.
- The agent's instructions, step budget and `try_recipe` tool were settled on the first three
  tasks, which are among the 50.

Full table: [`report.md`](results/repair/report.md). Every episode with its recipe, installed
versions and a shortened transcript: [`episodes.jsonl`](results/repair/episodes.jsonl). The run cost
about $1.7 in model calls (as reported by the router) and 69 searches.

### Stricter grades

"Repaired" above means that the standard check passed. A pass can still move a version the authors
pinned, or import nothing at all. The 109 recorded passing episodes were therefore graded again,
offline, at three further levels. Each level includes the ones before it:

- **identity**: every declared or added dependency taken from an index was reviewed as the project
  the repository means, not only as a name that matches. PyPI's description of each is in
  [`evidence.json`](results/repair/evidence.json).
- **declared limits**: every version limit in the installed files still holds, exact pins and ranges
  alike. CUDA labels such as `+cu121` are ignored, since the check installs CPU builds. A pin to a
  release that does not exist may move within its minor version.
- **imports**: the repository has a package of its own and it imports.

Tasks repaired out of 50. The first column is the number published above, unchanged.

| Model | Search | Check passes | + identity | + declared limits | + imports |
| --- | --- | --- | --- | --- | --- |
| DeepSeek-V4.1-Flash | no | 24 | 24 | 15 | 10 |
| | yes | 23 | 23 | 18 | 11 |
| GLM-5.3-Flash | no | 21 | 21 | 15 | 8 |
| | yes | 22 | 22 | 16 | 10 |
| Qwen3.5-9B | no | 8 | 8 | 3 | 3 |
| | yes | 11 | 11 | 5 | 5 |
| any of the six | | 25 | 25 | 20 | 12 |

The identity review removed nothing: the two name-only matches found earlier were already failed by
the check. The drop comes from moved versions and from repositories with no package to import. A
repair that stops early is not shown to be wrong: moving a version may have been the only way to
install, and that is not tested here. Intervals and the reason for every episode that moved a
version: [`strict.md`](results/repair/strict.md). `repairgym grade --dir results/repair` rebuilds
them without a network. Nothing was run again for these grades.

### Repeated runs

The tables above are one run per arm. Six models were then run three times each without search, on
the same 50 tasks with the same instructions, 15 steps and grading, on 25 to 27 December 2026.
Each cell is the mean number of tasks repaired out of 50, with the lowest and highest run.

![Mean and range of repaired tasks over three runs](results/charts/repeats.svg)

| Model (provider, weights) | Check passes | + identity | + declared limits | + imports |
| --- | --- | --- | --- | --- |
| GPT-6 Luna (OpenAI) | 28.3 (27 to 30) | 28.3 (27 to 30) | 16.0 (16 to 16) | 9.7 (9 to 10) |
| Claude Haiku 5.5 (Anthropic) | 26.7 (26 to 27) | 26.7 (26 to 27) | 17.7 (17 to 18) | 11.3 (11 to 12) |
| DeepSeek-V4.1-Flash (wafer, mxfp4) | 22.3 (19 to 24) | 22.3 (19 to 24) | 14.3 (13 to 15) | 9.0 (8 to 10) |
| MiniMax-M3.1-Flash (modelrun, fp4) | 19.3 (18 to 21) | 19.3 (18 to 21) | 12.7 (12 to 13) | 8.7 (8 to 9) |
| gpt-oss-120b (crusoe, bf16) | 16.3 (16 to 17) | 16.0 (16 to 16) | 7.7 (7 to 9) | 3.7 (3 to 4) |
| Qwen3-Coder-Next (parasail) | 9.3 (8 to 10) | 9.0 (8 to 10) | 4.0 (3 to 5) | 2.3 (2 to 3) |

MiniMax and gpt-oss were run again on 27 December after faults in this harness were fixed. Their
first three runs are kept in [`results/superseded`](results/superseded) and are not counted:

| Check passes, mean (range) | Before | After | Recipes submitted or graded, of 50 |
| --- | --- | --- | --- |
| MiniMax-M3.1-Flash | 10.7 (10 to 11) | 19.3 (18 to 21) | 12 to 14, then 23 to 26 |
| gpt-oss-120b | 13.3 (11 to 15) | 16.3 (16 to 17) | 11 to 17, then 17 to 22 |

- A numeric `python` such as `3.10` is now accepted. In the first MiniMax runs a `python` was
  rejected in 5 to 26 episodes a run; in the new ones once, for the string `3.10.0`.
- A recipe written as the last reply, in text and not as a tool call, is graded when the steps run
  out. This gave gpt-oss 10 of its 150 new episodes and 4 of its passes. The rule is applied to
  every model: in the other runs it found one DeepSeek recipe, which passed, and one Haiku recipe,
  which failed although Haiku had written that it was not submitting. The DeepSeek reply is cut off
  in the kept transcript, so a different recipe may have followed the one graded. Two other cut-off
  DeepSeek replies show no recipe and could not be checked further.
- **MiniMax still loses replies to the output cap.** 239 of its 1,807 replies (13%) came back
  empty, every one stopped at 4,000 tokens with the reasoning using all of them. The cap was not
  raised for one model. No other model has an empty reply in its transcripts. What MiniMax would
  do with more room was not tested.

The two sets of runs differ in more than these fixes (they are new samples, a day or two later), so
not all of each change is due to them. The new raw replies and finish reasons are in
[`raw.jsonl.gz`](results/repeats/raw.jsonl.gz); they were not saved for the other models.

- **GPT-6 Luna and Claude Haiku 5.5 passed the check most often** (28.3 and 26.7, ranges
  touching). All their runs are above all three of DeepSeek's.
- At "declared limits" and "imports" Haiku is ahead of Luna by under 2 tasks on average, a small
  gap on 50 tasks and three runs. All these figures fall well below "check passes": many passes
  moved a declared version or had no package to import.
- MiniMax is close to DeepSeek and their ranges overlap at every level. gpt-oss is behind both, and
  Qwen3-Coder-Next behind gpt-oss.
- A single run can be several tasks off: DeepSeek passed the check on 24, 24 and 19. Do not read a
  ranking into differences of that size in the one-run tables above.
- These are not the models of the first run, except DeepSeek, whose first run above is its run 1
  here. That run was interleaved with its search arm. GLM and Qwen3.5 were not repeated.

Settings: open models through the Hugging Face router with the provider pinned, at its default
sampling. GPT-6 Luna through OpenAI's Responses API at default reasoning effort (`medium`; its Chat
Completions API allows tools only with reasoning off). Claude Haiku 5.5 through Anthropic's Messages
API at default thinking and effort with prompt caching, run from a separate session. Both at most
4,000 output tokens per call.

Attempts stopped by the infrastructure (rate limits, exhausted credit, dropped connections,
sandbox faults) were run again and are kept in
[`errors.jsonl`](results/repeats/errors.jsonl); scored episodes are in
[`episodes.jsonl`](results/repeats/episodes.jsonl). Five tasks never got a scored episode and are
counted as not repaired: one in Qwen3-Coder-Next's run 2, where the sandbox kept failing, and four
in Haiku's run 3, which were tried, hit sandbox errors and were not rerun within that session's $2
sandbox cap. Those two runs could be up to one and four tasks higher. Some errors say a command
exceeded its time: the harness used to report any E2B timeout or disconnect that way, so they do
not show that anything ran too long, and agents may have seen the same message wrongly.

A later audit found three faults in grading, now fixed: limits on lines with a marker were not
read (this lowered the declared-limits figures, in both sets of tables); the rule for a pin outside
PyPI's releases failed `quippy-ase`, the right project, built from git; and an empty placeholder
package (`cuml-cu11==0.0.1`) counted as installed. The four affected recipes were run again in
fresh sandboxes, keeping the first grade as `first_grade`. One, Luna's run 3 on MOFDiff, ran out of
memory and on a second try out of install time, and is counted as failed although it passed a
separate trial during the audit: that cell may be one low. MOFDiff's install is close to the
sandbox's limits. Agents were also told of the false `quippy-ase` failure by `try_recipe`.

Other fixes made while running (the DeepSeek, Qwen, Luna and Haiku runs predate some of them): a
numeric `python` no longer crashes the check, a dropped command stream no longer hangs an episode,
and the checker is copied to a new path when a busy sandbox refuses the old one. The agent can read
the checker in its own sandbox, and some did; the reward still comes from a fresh sandbox. Per run
figures and costs: [`report.md`](results/repeats/report.md).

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
repairgym charts  --results results   # redraw the charts in this file
```

`pytest` runs without network access or keys.

## Related work

Automated environment setup is an existing research area; see for example
[EnvBench](https://arxiv.org/abs/2503.14443) and [SetupBench](https://arxiv.org/abs/2507.09063).
[arXiv:2612.23016](https://arxiv.org/abs/2612.23016) includes a sandboxed execution audit of code
released with biomedical ML papers. RepairGym is an independent, small implementation aimed at
recent cs.LG / cs.CL papers.
