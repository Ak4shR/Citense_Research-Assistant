# Security

## Reporting a vulnerability

Please report security problems privately through GitHub: on this repository's **Security** tab, choose
**Report a vulnerability**. Don't open a public issue. You'll get a reply within a few days, and a fix as soon as
one is ready.

## How user data is protected

Citense stores accounts, uploaded papers and conversations in Supabase (Postgres, EU region) and runs on Vercel.
The design goal is that a bug in the app's own code can't expose one person's data to another, because the
database itself enforces who can see what.

**Access control in the database, not just the app**
- Row-level security is on for every table. Every request from the browser and from the API runs as the signed-in
  person (their own access token, never a shared key), and the policies only return, change or delete their own rows.
  The only shared content is the read-only demo library.
- Updates are checked as strictly as inserts: a row can't be moved into someone else's project or paper, and an owner
  can't be changed.
- The browser roles have only the table rights the app uses. `TRUNCATE`, `TRIGGER` and `REFERENCES` are revoked;
  signed-out visitors can read the demo library and nothing else, and can't call the search functions.
- The service key is only used server-side, for the shared demo library, per-network rate limits, account deletion
  and cleanup. It is never sent to the browser.
- Uploaded PDFs live in a private storage bucket, in a folder per account that only that account can read or write.

**Authentication**
- Sign-in is by emailed link or guest session; there are no passwords to steal or reuse.
- The API validates every token with Supabase Auth on each request (cached for at most a minute).
- Redirects after sign-in only go to paths on this site.

**Input handling**
- Every database query is parameterised (PostgREST and SQL functions); no SQL is built from user text. Search text
  only ever reaches `websearch_to_tsquery` as a parameter.
- Request bodies are size-limited, ids must be UUIDs, storage paths must match `<your id>/<name>.pdf`, and text
  columns have length limits enforced by the database.
- The web app renders all model output and paper text as text (React escaping, no raw HTML) and only links to
  `http(s)` addresses. A Content-Security-Policy limits the browser to this site, Supabase and the API.
- Open-access PDFs are fetched only over HTTPS, only from public internet addresses (checked on every redirect),
  with a size cap and a PDF signature check, so the server can't be used to reach internal networks.

**Abuse and floods**
- Vercel's platform DDoS mitigation sits in front of both the site and the API.
- Every expensive action is limited per account and per hour, and also per network address and hour across all
  accounts, so creating many guest accounts doesn't get around the limits. Addresses are stored only as a keyed
  hash, for at most two days.
- The database refuses inserts beyond hard per-account limits (projects, papers, passages, conversations, messages,
  reports, uploads), so nobody can fill the shared database.
- If a limit can't be checked, the request is refused rather than allowed.
- Long jobs have time limits, and model calls fail over between providers instead of retrying indefinitely.

**Privacy and retention**
- People can delete their account from Account and usage; this removes their files and every row they own at once.
- Guest accounts unused for 30 days are deleted automatically, with their files.
- Papers are sent only to model providers that don't train on what they receive (Cloudflare Workers AI, Groq).
  Google Gemini's free tier is excluded because its terms allow using inputs to improve Google's products.
- Responses carry HSTS, `nosniff`, `X-Frame-Options: DENY`, a strict referrer policy and `no-store` caching for API
  data. The API docs page is disabled in production.

**Testing**

`supabase/tests/test_schema.py` runs the real migrations on Postgres and tries to break them: reading, changing and
moving another account's rows, signed-out writes, `TRUNCATE` and `DROP`, SQL injection through search, oversized text,
`javascript:` links and the per-account limits. `tests/test_cloud_api.py` attacks the API: forged and missing tokens,
malformed ids, path traversal, oversized bodies, per-network limits across many guest accounts, quota failures,
account deletion and internal addresses for PDF downloads. Both run in CI.

## What this can't promise

No system is unbreakable. Citense also depends on Supabase, Vercel and the model providers for the security of their
platforms, and on the owner keeping the service key secret. Please report anything you find.

## Threat model and operational boundaries

Untrusted inputs include documents, generated text, uploaded object names, browser requests, saved JSON and provider responses. Protect other accounts, private passages, credentials, free-tier budgets and evidence integrity. The project API queries with the caller's database role. Public health checks omit provider configuration. Failed agent events and provider logs omit exception bodies. Explicitly enable the Groq fallback only after organization-wide Zero Data Retention is active. A flag alone cannot attest to the provider's setting.

Cloud PDF processing rejects oversized files, encrypted documents that cannot be opened, documents over 120 pages and excessive extracted text. These bounds do not provide process isolation against every compressed PDF. Keep the parser patched. Do not accept a result row as verified without an exact quote on a known page. A successful lexical match cannot prove that the authors endorse an interpretation. Always inspect the linked evidence.

A trusted maintainer should run Supabase Security Advisor and Performance Advisor against the target project before release. Review grants, RLS, public storage, function search paths, missing indexes and query warnings. Do not apply automated database changes without schema tests.
