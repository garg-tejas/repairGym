# Audit report

Papers sampled: 210. Papers looked up so far: 210.

## Repositories

- Verified repository found: 162/210 = 77% (95% CI 71% to 82%)
- Found through an author link: 47, through search: 115
- Papers with candidates but none verified: 48

## Install and import

Repositories audited: 159.

- Dependencies installed: 79/159 = 50% (95% CI 42% to 57%)
- Package imports, among repositories with a package to import: 58/60 = 97% (95% CI 89% to 99%)

| Outcome | Repositories | Share (95% CI) |
| --- | --- | --- |
| no_install_file | 59 | 59/159 = 37% (95% CI 30% to 45%) |
| imports | 58 | 58/159 = 36% (95% CI 29% to 44%) |
| install_failed | 21 | 21/159 = 13% (95% CI 9% to 19%) |
| deps_installed | 19 | 19/159 = 12% (95% CI 8% to 18%) |
| import_failed | 2 | 2/159 = 1% (95% CI 0% to 4%) |

## Failure reasons

| Outcome | Reason | Repositories |
| --- | --- | --- |
| install_failed | resolution_conflict | 6 |
| install_failed | missing_module | 4 |
| install_failed | version_not_found | 3 |
| install_failed | package_layout | 3 |
| install_failed | needs_gpu | 2 |
| install_failed | other | 1 |
| install_failed | system_library | 1 |
| import_failed | needs_gpu | 1 |
| install_failed | build_failure | 1 |
| import_failed | missing_module | 1 |

## Run

- Sandbox time: 41.0 minutes, mean 15 s per attempt, about $0.11 at list price for 2 vCPU and 4 GiB
- Attempts lost to infrastructure errors: 0
