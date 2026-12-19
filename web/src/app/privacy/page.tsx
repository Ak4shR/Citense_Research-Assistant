import { Appearance } from "@/components/appearance";
import type { Metadata } from "next";
import Link from "next/link";
import { Logo } from "@/components/ui";

export const metadata: Metadata = { title: "Privacy" };

const UPDATED = "17 December 2026";

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mt-10">
      <h2 className="text-lg font-semibold tracking-tight text-ink">{title}</h2>
      <div className="mt-3 space-y-3 leading-relaxed text-ink-2">{children}</div>
    </section>
  );
}

export default function PrivacyPage() {
  return (
    <div className="min-h-screen">
      <header className="mx-auto flex max-w-3xl items-center justify-between px-6 py-5">
        <div className="flex items-center gap-3"><Logo /><Appearance /></div>
        <Link href="/library" className="text-sm font-medium text-pen hover:underline">
          Open Citense
        </Link>
      </header>
      <main className="mx-auto max-w-3xl px-6 pb-20 pt-6">
        <h1 className="text-3xl font-semibold tracking-tight text-ink">Privacy</h1>
        <p className="mt-2 text-sm text-ink-3">Last updated {UPDATED}</p>
        <p className="mt-6 leading-relaxed text-ink-2">
          Citense is a free research assistant built as a portfolio project. It keeps as little about you as it can,
          shows your work to nobody else, and lets you delete everything at any time.
        </p>

        <Section title="What is stored">
          <ul className="list-disc space-y-2 pl-5">
            <li>
              <span className="font-medium text-ink">Your account.</span> A guest session needs nothing from you. If
              you add an email address, it is stored so you can sign in with an emailed link. There are no passwords.
            </li>
            <li>
              <span className="font-medium text-ink">Your work.</span> Projects, the papers you add (the PDF and its
              text), your questions and the answers, reports, comparisons and literature reviews.
            </li>
            <li>
              <span className="font-medium text-ink">Usage counts.</span> How many questions and reports you ran in
              the last hour, to apply the free limits. To stop one network creating many guest accounts, your network
              address is counted as a one-way keyed hash. The address itself is never stored, and the counts are
              deleted after two days.
            </li>
          </ul>
          <p>There are no adverts, no analytics or tracking scripts, and no cookies beyond the sign-in session.</p>
        </Section>

        <Section title="Who can see it">
          <p>
            Only you. Every request to the database runs as your account, and the database itself refuses to return,
            change or delete any row that isn&apos;t yours. The only shared content is the read-only demo library.
          </p>
        </Section>

        <Section title="Where it goes">
          <ul className="list-disc space-y-2 pl-5">
            <li>
              <span className="font-medium text-ink">Supabase</span> stores your account, work and files, in the EU
              (Frankfurt), encrypted at rest.
            </li>
            <li>
              <span className="font-medium text-ink">Vercel</span> runs the website and API.
            </li>
            <li>
              <span className="font-medium text-ink">Cloudflare Workers AI</span> reads the passages needed to answer
              a question or write a report. Cloudflare does not use this content for training. Standard inference uses zero data retention, subject to legal obligations.
            </li>
            <li>
              <span className="font-medium text-ink">Groq</span> can serve as a backup only after the operator confirms zero data retention.
            </li>
            <li>
              <span className="font-medium text-ink">Semantic Scholar and arXiv</span> receive search terms and paper
              identifiers when you look for papers, never your files.
            </li>
          </ul>
          <p>Nothing is sold or shared with anyone else.</p>
        </Section>

        <Section title="How long it is kept, and deleting it">
          <p>
            Your work is kept until you delete it. You can delete a paper or project at any time, or delete your whole
            account in{" "}
            <Link href="/settings" className="font-medium text-pen hover:underline">
              Account and usage
            </Link>
            , which removes everything, files included, straight away. Guest accounts that haven&apos;t been used for
            30 days are deleted automatically with everything in them.
          </p>
        </Section>

        <Section title="Security">
          <p>
            Connections are encrypted (HTTPS only). Access is enforced by database row-level security rather than by
            the app alone, accounts have hard storage limits, and requests are rate-limited per account and per
            network. No system can promise to be unbreakable; if you find a problem, please report it.
          </p>
        </Section>

        <Section title="Questions">
          <p>
            Open an issue on{" "}
            <a href="https://github.com/Ak4shR/Citense_Research-Assistant/issues" className="font-medium text-pen hover:underline">
              GitHub
            </a>
            . Please report security problems privately through GitHub&apos;s &quot;Report a vulnerability&quot; on the
            repository&apos;s Security tab.
          </p>
        </Section>
      </main>
    </div>
  );
}
