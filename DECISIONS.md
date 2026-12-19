# Engineering decisions

## Phase 4

- Keep the existing free provider chain and manual evaluation schedule. Automated checks run on local fixtures and the checksum-pinned corpus. No live database, embedding index, authentication or provider configuration changes.
- Preserve the reviewed branch stack. Each pull request targets the previous phase. Production stays on main until the owner merges.
- Progress events replace public drafts. Only the checked answer is saved and unsupported text stays out of public sentence metadata.
- Use the existing self-hosted serif and sans faces, semantic colors and system appearance by default. Remember explicit preferences locally. The original PDF page stays on a white sheet to preserve charts and scanned images, surrounded by the themed reader and evidence controls.
- Show existing reports and activity only within the authorized project. Never start model work from navigation. Treat account quotas as an upper bound since other users on a shared network may also consume its allowance.
