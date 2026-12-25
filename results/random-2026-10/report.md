# Audit report

Papers sampled: 500. Papers looked up so far: 300.

## Repositories

- Verified repository found: 76/300 = 25% (95% CI 21% to 31%)
- Found through an author link: 40, through search: 36
- Papers with candidates but none verified: 224

## Install and import

Repositories audited: 76.

- Dependencies installed: 53/76 = 70% (95% CI 59% to 79%)
- Package imports, among repositories with a package to import: 27/27 = 100% (95% CI 88% to 100%)

| Outcome | Repositories | Share (95% CI) |
| --- | --- | --- |
| imports | 27 | 27/76 = 36% (95% CI 26% to 47%) |
| deps_installed | 26 | 26/76 = 34% (95% CI 25% to 45%) |
| no_install_file | 14 | 14/76 = 18% (95% CI 11% to 29%) |
| install_failed | 9 | 9/76 = 12% (95% CI 6% to 21%) |

## Failure reasons

| Outcome | Reason | Repositories |
| --- | --- | --- |
| install_failed | missing_module | 4 |
| install_failed | resolution_conflict | 2 |
| install_failed | invalid_metadata | 1 |
| install_failed | python_version | 1 |
| install_failed | package_layout | 1 |

## Run

- Sandbox time: 18.9 minutes, mean 15 s per attempt, about $0.05 at list price for 2 vCPU and 4 GiB
- Attempts lost to infrastructure errors: 0
