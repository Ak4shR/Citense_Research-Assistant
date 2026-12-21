import { Edition } from "@/components/news/edition";
import Link from "next/link";
import { ArrowUpRight, ShieldCheck, BookOpenText, PanelLeftOpen, Quote } from "lucide-react";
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

export default function Home() {
  return (
    <div className="home">
      <header>
        <Logo />
        <nav className="home-sections" aria-label="Explore">
          <a href="#demo">Example library</a>
          <a href="#privacy">Privacy</a>
        </nav>
        <nav aria-label="Account">
          <Appearance />
          <Link href="/login">Sign in</Link>
          <TryButton destination="library">Try it free</TryButton>
        </nav>
      </header>
      <main>
        <section className="hero">
          <div>
            <h1>Read across papers. <br />See the <em>evidence.</em></h1>
            <p>Compare results, ask a question and follow each claim back to the exact passage in your library.</p>
            <div className="hero-actions">
              <Link href="/demo">Try the demo <ArrowUpRight size={19} /></Link>
              <Link href="/login?next=/library">Upload a paper</Link>
            </div>
          </div>
          <Specimen />
          <small>News summarization · Five papers · No sign-up</small>
        </section>
        <section className="walk" id="demo">
          <h2>From a score to its source.</h2>
          <p>Explore the same five papers. Select a score to see the published row, or switch to Ask for a cited answer.</p>
          <Edition />
        </section>
        <section className="use-cases">
          <article><BookOpenText /><h2>Read a paper</h2><p>Start with a report on contributions, methods and limitations. Check the datasets and metrics as you read.</p></article>
          <article><PanelLeftOpen /><h2>Compare studies</h2><p>Put the methods side by side. Check which experiments share a setup before interpreting the difference.</p></article>
          <article><Quote /><h2>Write a review</h2><p>Trace research connections in the citation map. Export your literature review with the sources attached.</p></article>
        </section>
        <section className="trust" id="privacy">
          <div><ShieldCheck /><h2>Know what was checked.</h2></div>
          <div>
            <details open><summary>How are answers verified?</summary>
              <p>Citense checks each sentence against the cited passages and removes unsupported statements. Checks can miss context. Open the highlighted passage before you quote it.</p>
            </details>
            <details><summary>Who can read my papers?</summary>
              <p>Access controls separate accounts. Selected passages go to the configured AI providers for processing. You can delete your papers or your account. <Link href="/privacy">Privacy details</Link></p>
            </details>
            <details><summary>Can I try it without uploading a PDF?</summary>
              <p>The demo includes read-only comparisons, reports and saved questions. Choose Try it free to start your own project.</p>
            </details>
          </div>
        </section>
        <div className="closing"><h2>Bring your own papers.</h2><Link href="/login?next=/library">Start a project <ArrowUpRight size={18}/></Link></div>
      </main>
      <footer><Logo /><Link href="/privacy">Privacy</Link></footer>
    </div>
  );
}
