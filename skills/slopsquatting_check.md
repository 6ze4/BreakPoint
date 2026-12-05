# Slopsquatting & Hallucinated Packages

AI assistants sometimes invent package names. Attackers register those names and ship malware.

## Look for
- Dependencies in package.json, requirements.txt, pyproject.toml or go.mod that look invented, misspelled, or are near-copies of popular packages (e.g. `reqeusts`, `lodahs`).
- Imports of packages that are not declared in any manifest.
- Install scripts (`preinstall`, `postinstall`) or dependencies pulled from raw URLs or git branches.
- Unpinned versions (`*`, `latest`) with no lock file.

## Recommended fix
Verify the package on the official registry, check its age, maintainers and source repository, remove anything unverified, pin versions and commit the lock file.
