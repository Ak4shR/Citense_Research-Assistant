# Engineering decisions

## Phase 4

- Keep the existing free provider chain and manual evaluation schedule. Automated checks run on local fixtures and the checksum-pinned corpus. No live database, embedding index, authentication or provider configuration changes.
- Preserve the reviewed branch stack. Each pull request targets the previous phase. Production stays on main until the owner merges.
- Progress events replace public drafts. Only the checked answer is saved and unsupported text stays out of public sentence metadata.
- Use the existing self-hosted serif and sans faces, semantic colors and system appearance by default. Remember explicit preferences locally. The original PDF page stays on a white sheet to preserve charts and scanned images, surrounded by the themed reader and evidence controls.
- Show existing reports and activity only within the authorized project. Never start model work from navigation. Treat account quotas as an upper bound since other users on a shared network may also consume its allowance.
- Research notes use two fixed sections, saving the planning call. The preview counts logical model operations for two passes, excluding provider retries. Report batches default to three and stop on error. Reading activity uses reports and cited answers because there is no persistent open event.
- The map is built on demand from readable bibliography titles, with at most five spaced Semantic Scholar corroborations for papers with public IDs. Never send uploaded text to Scholar. These are candidate references, with exact page evidence. Ambiguous titles are skipped. Method groups require matching text in a verified section and its passage, leaving other papers unclassified.
