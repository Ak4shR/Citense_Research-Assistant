import Link from "next/link";
import { Edition } from "@/components/news/edition";
import { Logo } from "@/components/ui";
import { Appearance } from "@/components/appearance";

export const metadata = { title: "News summarization · Research demo" };
export default function Demo() {
  return (
    <main className="mx-auto max-w-6xl px-3 pb-20">
      <div className="flex items-center justify-between py-5">
        <Logo />
        <Appearance />
      </div>
      <h1 className="my-6 font-serif text-4xl">Five ways to summarize the news</h1>
      <p className="mb-6 text-ink-2">Explore a read-only collection. Every excerpt links to its original paper.</p>
      <Edition full />
      <p className="mt-8 text-center">
        <Link className="text-pen underline" href="/login">
          Open the workspace for your own papers and the retrieval demo
        </Link>
      </p>
    </main>
  );
}
