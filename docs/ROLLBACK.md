# Release and rollback

1. Record both currently serving Vercel deployment IDs and their Git revisions privately before a release. Check that the existing API can still serve the previous web build. Preserve the previous pair and server configuration.
2. Review the entire branch stack and test both preview origins together. Confirm CI, the hosted data-retention setting, Security Advisor, Performance Advisor and the smoke checklist. Keep main unchanged until all blockers are resolved.
3. If errors, wrong evidence or access-control regressions appear, halt rollout. In Vercel open citense-web, select the recorded previous production deployment and use Rollback. Repeat for citense-api. If the API is the source of data exposure, restore it first. Avoid a new build from the broken revision.
4. Confirm the serving versions and check the home page and shallow health endpoint once. Use isolated accounts in a preview for session, project and evidence checks. Inspect aggregate errors without copying private content. Never weaken RLS or disable quotas to recover.
5. These phases have no live migration. Do not restore a database snapshot or delete uploads. A results-version change can cause cache misses. Regenerate only on explicit request within budget.
6. Prepare a corrective or revert branch from the released revision, rerun CI and repeat the preview checklist before any new promotion. Record the incident timeline and affected revisions.
