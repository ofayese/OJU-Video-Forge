# Development Self-Review Policy (narration script approval)

Status: **Development-only exception, proposed for owner approval.** Production
separation of duties is unchanged.

## 1. The conflict with AGENTS.md S9

`AGENTS.md` S9 states:

> Reviewers must be project owners/reviewers and must not be the requester or an
> agent service identity.

Git history shows that rule was authored in `c19a70e` (2026-11-20) as intent; no
API endpoint ever enforced it. `git log -S "must not be the requester" -- AGENTS.md`
returns only that commit, and no commit in `app/api.py` ever contained a
separation check before the change described here.

So before this change the running application permitted requester self-review
**implicitly and silently**, by omission. That is worse than either extreme: the
documented safeguard did not exist, and nothing recorded that a review had been a
self-review. Every narration approval recorded in the development database was
therefore taken by the same person who requested it, presented as an ordinary
independent approval.

Given the mission's instruction not to silently override the repository's
authoritative requirement, this document records the conflict rather than
pretending the requirement does not apply.

## 2. Decision taken

Enforce S9 in code, then carve out exactly one narrow, explicit, auditable
development exception. Production behaviour becomes _stricter_ than it was:
self-review is refused by default, in every environment, including
`APP_ENV=development` unless every condition below holds.

## 3. Enforcement point

`app/api.py`, `approve_narration`
(`POST /v1/projects/{project_id}/narrations/{narration_id}/approval`).

The narration revision records `editor_id` - the authenticated user who authored
the current script revision, including the worker draft. If the caller is that
same user, the request is a self-review:

- `dev_self_review_policy()` returns an allowance, and the approval proceeds; or
- it returns `None`, and the request is refused with `403`
  `"The reviewer must differ from the requester"`.

The separate **rendered-media** review boundary (`/v1/jobs/{job_id}/review`) is
not affected. It remains service-account/owner scoped as designed and is documented
as such in `frontend/src/ui/ReviewPanel.tsx`.

## 4. Conditions for the exception

All must hold, evaluated per request in `dev_self_review_policy()`:

| Condition                             | Setting / source                                 |
| ------------------------------------- | ------------------------------------------------ |
| Explicitly enabled                    | `DEV_SELF_REVIEW_ENABLED=true` (default `false`) |
| Development environment only          | `APP_ENV=development`                            |
| Explicit project allowlist            | `DEV_SELF_REVIEW_PROJECTS=<uuid>,<uuid>`         |
| Authorized project owner              | `project_memberships.role == "owner"`            |
| Authenticated user                    | `actor.user_id is not None`                      |
| Explicit approval or rejection action | request body `decision`                          |

`APP_ENV=production` and `APP_ENV=test` are both rejected even if the flag is set
in the environment; the check is `settings.app_env != "development"`, not
"not production".

## 5. What the exception does _not_ relax

Unchanged for a self-review: project membership, narration/media identity, media
SHA-256, `expected_revision` match, stage must be `awaiting_script_approval`,
non-empty authored script, evidence validation, and the human decision itself.
Nothing is approved automatically; the exception only decides whether the same
person may act as both requester and reviewer. It cannot be enabled by an API
request - it is process configuration only.

## 6. Audit and provenance

A permitted self-review is recorded twice, inside the same transaction as the
decision:

- `audit_events.action = "script_approved:<rev>:development_self_review"`
  (or `script_rejected:<rev>:development_self_review`).
- `narrations.analysis.review_provenance[]` gains an entry with `policy`,
  `app_env`, `project_id`, `actor_user_id`, `requester_user_id`, `revision`,
  `decision`, and `at`.

Ordinary approvals keep the pre-existing `script_approved:<rev>` action, so the
absence of the suffix is itself the signal of independent review.

## 7. Deployment

The settings are read per process at request time via `get_settings()`, so an
enabled exception requires recreating the API (and worker, for consistency) with
the new environment. That is a separate deployment authorisation; this change was
validated without rebuilding or restarting running containers.

## 8. Tests

`tests/test_dev_self_review.py` covers: success when enabled, refusal when
disabled, refusal in production/test, non-member and non-allowlisted-project
refusal, stale revision refusal, evidence validation, explicit rejection,
audit and provenance records, and the absence of automatic approval.
