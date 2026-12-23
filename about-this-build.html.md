# About this build

This documentation was built on **2026-12-23 19:27 UTC** from commit 76977a8 on branch main, for **creel 0.1.7** (from pyproject.toml).

#### WARNING
The documentation and the package may be misaligned:

- The documented version (0.1.7) is behind the latest release on PyPI (0.1.8): `pip install creel` gives newer code than these docs describe.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | 76977a83e434aca3f2a9616052e408430423d6bb |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/creel      |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/creel                                                              |
| Run          | 51418492531                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | 76977a83e434aca3f2a9616052e408430423d6bb (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.32  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                           |
|---------------|---------------------------|
| theme         | auto (Sphinx theme furo)  |
| accent        | #006981                   |
| api_generator | autosummary               |
| ignore        | tests/, scrap/, examples/ |
| agent_outputs | true                      |
| aggregates    | md                        |
| ai_artifacts  | true                      |

## Package on PyPI

Latest release: 0.1.8, newer than the documented version (0.1.7).

## Reproduce

```bash
git clone https://github.com/thorwhalen/creel && cd creel
git checkout 76977a83e434aca3f2a9616052e408430423d6bb
pip install "epythet==0.2.32"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).
