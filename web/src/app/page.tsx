import { Edition } from "@/components/news/edition";
import Image from "next/image";
import Link from "next/link";
import { ArrowUpRight, ShieldCheck } from "lucide-react";
import { Appearance } from "@/components/appearance";
import { Specimen } from "@/components/landing/specimen";
import { TryButton } from "@/components/landing/try-button";
import { Logo } from "@/components/ui";
import "./home.css";

export const metadata = {
  title: { absolute: "Compare research papers with cited evidence | Citense" },
  description: "Explore paper reports, side-by-side results and answers linked to the original PDF. Try five research papers without signing up.",
  openGraph: {
    title: "Compare research papers with Citense",
    description: "Trace a result from the comparison to the original paper.",
    images: [{ url: "https://citense-web.vercel.app/screens/matrix-light.png", alt: "Citense comparison with inline sources" }],
  },
};

const features = [
  [
    "matrix",
    "Compare the evidence, row by row.",
    "Read methods, datasets and limitations side by side. Follow any cited finding back to the paper. Check the evaluation setup before comparing scores.",
    "RAG and Self-RAG comparison with inline citations",
  ],
  [
    "network",
    "See who cites whom.",
    "Follow a connection to the bibliography entry behind it. Larger circles identify papers cited more often within your project.",
    "Citation graph of five research papers with arrows to cited papers",
  ],
  [
    "report",
    "Read the findings first.",
    "Start with a paper’s contribution. Follow the citations through its methods, results and limitations. Values without a supporting passage stay out of the results table.",
    "Self-RAG report with source markers for each section",
  ],
] as const;

export default function Home() {
  return (
    <div className="home">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-3 py-5 sm:px-6">
        <Logo />
        <nav className="flex items-center gap-1 sm:gap-3">
          <Appearance />
          <Link href="/login" className="rounded px-2 py-2 text-sm font-medium">
            Sign in
          </Link>
          <TryButton destination="library">Try it free</TryButton>
        </nav>
      </header>
      <main>
        <div className="hero">
          <h1>
            Compare research papers.
            <br /> See the <em>evidence.</em>
          </h1>
          <p>
            For researchers and students reading across studies. Get cited answers, read paper reports, compare
            results in charts and trace citation maps.
          </p>
          <div className="hero-actions">
            <Link href="/demo">
              Try the demo — no sign-up <ArrowUpRight size={18} />
            </Link>
            <Link href="/login?next=/library">Upload a paper</Link>
          </div>
        </div>
        <div className="px-3">
          <Edition />
        </div>
        <div className="mx-auto mb-12 mt-20 max-w-4xl px-6 text-center">
          <h2 className="text-4xl">From an answer to the original sentence</h2>
          <p className="mt-4 text-ink-2">Try the source buttons in this example from our retrieval library.</p>
        </div>
        <Specimen />
        <div className="key-action text-center">
          <TryButton>
            Explore five papers <ArrowUpRight size={18} />
          </TryButton>
        </div>
        <section className="checks">
          <div>
            <h2>What gets checked?</h2>
            <p>
              Citense searches the papers you select, drafts an answer, then checks each sentence against its citations.
              Claims that fail the checks are removed. Use the highlighted passage to judge the interpretation yourself.
            </p>
          </div>
        </section>
        <div className="tour">
          {features.map(([id, title, body, alt]) => (
            <section key={id}>
              <div>
                <h2>{title}</h2>
                <p>{body}</p>
              </div>
              <div className={"product-shot " + id}>
                {(["light", "dark"] as const).map((theme) => (
                  <Image
                    key={theme}
                    src={"/screens/" + id + "-" + theme + ".png"}
                    alt={alt}
                    width={id === "network" ? 400 : id === "matrix" ? 1070 : 532}
                    height={id === "network" ? 400 : id === "matrix" ? 800 : 980}
                    unoptimized
                    className={theme}
                  />
                ))}
              </div>
            </section>
          ))}
          <section>
            <div>
              <ShieldCheck size={32} className="mb-4 text-pen" />
              <h2>Your library stays private.</h2>
            </div>
            <div>
              <p>
                Access controls separate accounts. Citense sends selected passages to configured AI services for
                processing. You can delete your papers or your account in the workspace.
              </p>
              <Link href="/privacy" className="mt-4 inline-block text-pen underline underline-offset-4">
                How your data is handled
              </Link>
            </div>
          </section>
        </div>
        <div className="closing key-action">
          <h2>Start with a paper.</h2>
          <TryButton>
            Open the demo library <ArrowUpRight size={18} />
          </TryButton>
        </div>
      </main>
      <footer className="mx-auto flex max-w-6xl items-center justify-between px-6 py-7 text-sm">
        <Logo />
        <Link href="/privacy">Privacy</Link>
      </footer>
    </div>
  );
}
