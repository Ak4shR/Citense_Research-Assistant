import { Appearance } from "@/components/appearance";
import Link from "next/link";
import { Specimen } from "@/components/landing/specimen";
import { TryButton } from "@/components/landing/try-button";
import { Logo } from "@/components/ui";

const CAN_DO = [
  {
    title: "Ask across your papers",
    text: "Questions are answered only from the papers in a project. Press a citation to see the exact passage, highlighted on its page in the PDF.",
  },
  {
    title: "A report for every paper",
    text: "Summary, method, findings and limitations, plus the datasets and numbers the paper reports. Each number is checked against the text.",
  },
  {
    title: "Compare side by side",
    text: "Two to six papers in one table, with reported results lined up by dataset and a note on when each approach is the better fit.",
  },
  {
    title: "Find what to read next",
    text: "Similar papers, citing papers and references from Semantic Scholar. Add one in a click; arXiv and open-access PDFs come in full.",
  },
  {
    title: "Write a literature review",
    text: "Planned, drafted and fact-checked section by section from your project's papers, with numbered citations you can follow.",
  },
  {
    title: "Cite in any style",
    text: "BibTeX, APA, MLA, IEEE or RIS for one paper or a whole selection, ready to paste into your reference manager.",
  },
];

const STEPS = [
  ["Find the passages", "Your question is matched against every passage by meaning and by keyword, then the best ones are re-ranked."],
  ["Write from them alone", "The model answers using only those passages and cites one for every sentence."],
  ["Check every sentence", "Each claim is tested against the passage it cites. Numbers must appear in the source; quotes must match."],
  ["Remove what fails", "Unsupported sentences are taken out before you see the answer, and the checks stay open for you to read."],
];

export default function Home() {
  return (
    <div className="min-h-screen">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-3 py-5 sm:px-6">
        <Logo />
        <nav className="flex items-center gap-1 sm:gap-2">
          <Appearance />
          <Link href="/login" className="rounded px-1 sm:px-3 py-2 text-[15px] font-medium text-ink-2 hover:text-ink">
            Sign in
          </Link>
          <TryButton>Try it free</TryButton>
        </nav>
      </header>

      <main>
        <section className="mx-auto grid max-w-6xl items-center gap-14 px-6 pb-20 pt-10 lg:grid-cols-[1.05fr_1fr] lg:pt-16">
          <div>
            <h1 className="max-w-[16ch] text-[2.6rem] font-semibold leading-[1.05] tracking-[-0.025em] sm:text-[3.4rem]">
              Answers you can trace to the page.
            </h1>
            <p className="mt-6 max-w-[52ch] font-serif text-lg leading-relaxed text-ink-2">
              Citense reads the research papers you give it and answers from them alone. Every sentence points to the passage it came from, and
              anything the papers don&apos;t support is removed before you read it.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <TryButton>Try it with example papers</TryButton>
              <Link href="/login" className="inline-flex h-10 items-center rounded-[var(--radius-control)] border border-rule-2 bg-sheet px-4 font-medium hover:border-ink-3">
                Sign in with email
              </Link>
            </div>
            <p className="mt-4 text-sm text-ink-3">Free. No account needed to try it.</p>
          </div>
          <Specimen />
        </section>

        <section className="border-t border-rule bg-sheet">
          <div className="mx-auto max-w-6xl px-6 py-16">
            <h2 className="max-w-[28ch] text-2xl font-semibold tracking-tight">Everything you do with a stack of papers, in one place</h2>
            <dl className="mt-10 grid gap-x-12 gap-y-9 sm:grid-cols-2 lg:grid-cols-3">
              {CAN_DO.map((f) => (
                <div key={f.title}>
                  <dt className="font-semibold">{f.title}</dt>
                  <dd className="mt-1.5 text-ink-2">{f.text}</dd>
                </div>
              ))}
            </dl>
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-6 py-16">
          <h2 className="text-2xl font-semibold tracking-tight">How an answer is checked</h2>
          <ol className="mt-8 grid gap-8 md:grid-cols-4">
            {STEPS.map(([title, text], i) => (
              <li key={title} className="border-t-2 border-ink pt-4">
                <span className="text-sm font-semibold text-pen">Step {i + 1}</span>
                <h3 className="mt-1 font-semibold">{title}</h3>
                <p className="mt-1.5 text-ink-2">{text}</p>
              </li>
            ))}
          </ol>
          <div className="mt-14 flex flex-wrap items-center gap-4 rounded-[var(--radius-panel)] bg-ink px-6 py-6 text-white sm:px-8">
            <p className="mr-auto max-w-[48ch] text-lg">Start with five landmark papers on retrieval and RAG, or bring your own.</p>
            <TryButton variant="secondary">Open the demo library</TryButton>
          </div>
        </section>
      </main>

      <footer className="border-t border-rule">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-6 py-6 text-sm text-ink-3">
          <span>Citense, built by Akash Rajkumar</span>
          <span className="flex gap-5">
            <Link href="/privacy" className="hover:text-ink">
              Privacy
            </Link>
            <a href="https://github.com/Ak4shR/Citense_Research-Assistant" className="hover:text-ink">
              Source code on GitHub
            </a>
          </span>
        </div>
      </footer>
    </div>
  );
}
