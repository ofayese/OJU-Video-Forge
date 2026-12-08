# Worktree reconciliation manifest — 2026-12-08

Preservation performed before any cleanup. Read-only verification only; nothing
destructive was executed.

- Base commit: `eac52a3` (origin/main, PR #99 merge)
- Working tree at inventory: tracked tree **clean** (`git status --porcelain -uno` empty),
  no staged changes, 0 ahead / 0 behind `origin/main`.
- Untracked files: 33

## Preservation artifacts (outside the repository)

Directory: `C:\Users\akoso\OJU-Preservation\worktree-20261208-180018\`

| File                     | Contents                                           |
| ------------------------ | -------------------------------------------------- |
| `BASE_COMMIT.txt`        | `eac52a3`                                          |
| `git-status.txt`         | full `git status --porcelain=v1 -uall`             |
| `untracked-files.txt`    | literal untracked path list                        |
| `untracked-sha256.txt`   | SHA-256 of every untracked file                    |
| `untracked-worktree.zip` | the untracked files themselves, with structure     |
| `repo-all-refs.bundle`   | `git bundle create --all` — every local/remote ref |

The zip was opened and its entry count verified; `git bundle verify` reported the
bundle is OK and contains the base history. No secret-bearing content was found
(scanned tracked/untracked text files for private keys, bearer tokens, cloud
keys, `password=` literals).

## Classification of outstanding items

| #   | Path(s)                                                                                  | Class                                    | On main?                   | Disposition                                                 |
| --- | ---------------------------------------------------------------------------------------- | ---------------------------------------- | -------------------------- | ----------------------------------------------------------- |
| 1   | `desktop/electron/scripts/packaging-preflight.js`                                        | E — concurrent contributor (Milestone 6) | No                         | Preserved; not committed (ownership not established)        |
| 2   | `desktop/electron/scripts/generate-release-manifest.js`                                  | E                                        | No                         | Preserved; not committed                                    |
| 3   | `scripts/windows-desktop-acceptance.ps1`                                                 | E                                        | No                         | Preserved; not committed                                    |
| 4   | `compose.acceptance.local.yaml`                                                          | E                                        | No                         | Preserved; not committed                                    |
| 5   | `docs/operations/WINDOWS-ACCEPTANCE-PROCEDURE.md`                                        | E (doc)                                  | No                         | Preserved; overlaps main's manual checklist — owner review  |
| 6   | `docs/operations/WINDOWS-CODE-SIGNING-AND-UPDATES.md`                                    | E (doc)                                  | No                         | Preserved; owner-gated signing policy                       |
| 7   | `docs/operations/WINDOWS-RELEASE-NOTES-0.1.0.md`                                         | E (doc)                                  | No                         | Preserved; public-release wording — owner approval          |
| 8   | `docs/reviews/CI-SECURITY-FALLBACK-REVIEW-2026-12-07.md`                                 | E (evidence)                             | No                         | Preserved                                                   |
| 9   | `docs/reviews/PRODUCTION-DEPLOYMENT-REPORT-2026-12-06.md`                                | E (evidence)                             | No                         | Preserved; production-deployment report                     |
| 10  | `docs/reviews/evidence/2026-12-07-desktop-m6/` (19 files: 13 PNG, mp4, json, SHA256SUMS) | E (evidence)                             | No                         | Preserved; SHA256SUMS references an uncommitted `setup.exe` |
| 11  | `desktop/docs/reviews/evidence/2026-12-08-desktop-m7/*.png` (5)                          | C/D — my own harness strays              | The canonical d1 PNG is    | Removed (artifacts, not source)                             |
| 12  | `frontend/docs/reviews/evidence/2026-12-08-desktop-m7/21-guard-diag.png`                 | C/D — my own harness stray               | No (deleted from evidence) | Removed (artifact)                                          |

Items 11 and 12 are this agent's own artifacts from the earlier Electron harness
(a relative-path bug wrote them under `desktop/` and `frontend/`); they are not
product source and are byte-preserved in the archive before removal.

## Concurrent-work boundary

Local branches not owned by this work (`pr59-validation-final`,
`narration/fix-*`, `kokoro-*`, …) and the other linked worktrees were **not**
touched. No open PR was affected.
