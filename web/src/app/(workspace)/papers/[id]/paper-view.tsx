"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { ArrowLeft, BookMarked, ExternalLink, FileText, PanelRightClose, PanelRightOpen } from "lucide-react";
import { apiGet } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { getPages, getPaper, getProject, pdfUrl } from "@/lib/data";
import { useAsync } from "@/lib/hooks";
import { PartialEvidence } from "@/components/partial-evidence";
import { JobControls } from "@/components/job-controls";
import { useAgentJob } from "@/lib/job";
import { useMediaQuery } from "@/lib/media";
import { useProjects } from "@/lib/projects";
import type { Citation, Paper, Report, ScholarPaper } from "@/lib/types";
import { AgentFlow } from "@/components/agent-flow";
import { Chat } from "@/components/chat";
import { CiteDialog } from "@/components/cite-dialog";
import type { PdfTarget } from "@/components/pdf-viewer";
import { ReportView } from "@/components/report-view";
import { ScholarRow } from "@/components/scholar";
import { TextViewer } from "@/components/text-viewer";
import { Button, EmptyState, ErrorNote, Skeleton, Spinner, Tabs, authorsLine, cx } from "@/components/ui";

const PdfViewer = dynamic(() => import("@/components/pdf-viewer"), {
  ssr: false,
  loading: () => (
    <div className="flex h-full items-center justify-center text-ink-3">
      <Spinner />
    </div>
  ),
});

type Tab = "report" | "ask" | "related" | "about";

export function PaperView({ id }: { id: string }) {
  const paper = useAsync(`paper:${id}`, () => getPaper(id));
  const [tab, setTab] = useState<Tab>("report");
  // arriving from a project answer: open the cited page
  const params = useSearchParams();
  const [target, setTarget] = useState<PdfTarget>(() => {
    const page = Number(params.get("page"));
    return page > 0 ? { page, text: params.get("passage") ?? "", nonce: Date.now() } : null;
  });
  const [showReader, setShowReader] = useState(true);
  const [citing, setCiting] = useState(false);
  const wide = useMediaQuery("(min-width: 1024px)");

  const p = paper.data;
  if (paper.loading && !p) {
    return (
      <div key="paper-loading" className="space-y-4 px-6 py-10">
        <Skeleton className="h-8 w-2/3" />
        <Skeleton className="h-64" />
      </div>
    );
  }
  if (!p) return <EmptyState title="This paper doesn't exist or isn't shared with you." action={<Link href="/library" className="font-medium text-pen">Back to projects</Link>} />;

  const open = (c: Citation, evidence?: string) => {
    setShowReader(true);
    setTarget({ page: c.page, text: evidence || c.snippet, nonce: Date.now() });
  };

  return (
    <div className="flex h-[calc(100dvh-65px)] flex-col">
      <header className="max-h-[38dvh] shrink-0 overflow-auto border-b border-rule bg-sheet px-5 py-4 sm:px-6">
        <Link href={`/projects/${p.project_id}`} className="inline-flex items-center gap-1 text-sm text-ink-3 hover:text-pen">
          <ArrowLeft className="size-3.5" /> Project
        </Link>
        <div className="mt-1 flex items-start justify-between gap-4">
          <div className="min-w-0">
            <h1 className="text-xl font-semibold leading-snug tracking-tight">{p.title}</h1>
            <p className="mt-0.5 text-sm text-ink-2">
              {authorsLine(p.authors, 5)}
              {p.year ? `, ${p.year}` : ""}
              {p.venue ? `. ${p.venue}` : ""}
            </p>
          </div>
          <div className="flex shrink-0 gap-1">
            <Button variant="secondary" size="sm" onClick={() => setCiting(true)}>
              <BookMarked className="size-4" /> Cite
            </Button>
{wide && (
            <Button variant="ghost" size="sm" onClick={() => setShowReader((s) => !s)} aria-label={showReader ? "Hide the paper" : "Show the paper"}>
              {showReader ? <PanelRightClose className="size-4" /> : <PanelRightOpen className="size-4" />}
            </Button>
            )}
          </div>
        </div>
      </header>

      <div className={cx("grid min-h-0 flex-1", showReader && wide ? "grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)]" : "grid-cols-[minmax(0,1fr)]")}>
        <section className={cx("flex min-h-0 min-w-0 flex-col", showReader && wide && "border-r border-rule")}>
          <div className="px-6">
            <Tabs
              className="mt-2 project-tabs"
              value={tab}
              onChange={setTab}
              items={[
                { value: "report", label: "Report" },
                { value: "ask", label: "Ask" },
                { value: "related", label: "Related papers" },
                { value: "about", label: "About" },
              ]}
            />
          </div>
          <div role="region" aria-label="Paper details" tabIndex={0} className={cx("min-h-0 flex-1 px-6 py-5", tab === "ask" ? "flex flex-col" : "overflow-y-auto")}>
            <div className={cx("mx-auto w-full max-w-[72ch]", tab === "ask" && "flex min-h-0 flex-1 flex-col")}>
              {tab === "report" && <ReportTab paper={p} onOpen={open} />}
              {tab === "ask" && (
                <Chat
                  paperId={p.id}
                  projectId={p.project_id}
                  paperIds={[p.id]}
                  onOpenSource={open}
                  showTitles={false}
                  placeholder="Ask about this paper"
                  suggestions={["What is the main contribution?", "How was the method evaluated?", "What are the limitations?"]}
                />
              )}
              {tab === "related" && <RelatedTab paper={p} />}
              {tab === "about" && <AboutTab paper={p} />}
            </div>
          </div>
        </section>
        {showReader && wide && (
          <section className="min-h-0" aria-label="Paper">
            <Reader paper={p} target={target} />
          </section>
        )}
      </div>
      {/* small screens: the passage opens below the answer as a sheet */}
      {target && !wide && <MobileReader paper={p} target={target} onClose={() => setTarget(null)} />}
      <CiteDialog open={citing} onClose={() => setCiting(false)} paperIds={[p.id]} />
    </div>
  );
}

function MobileReader({ paper, target, onClose }: { paper: Paper; target: PdfTarget; onClose: () => void }) {
  return (
    <div className="fixed inset-x-0 bottom-0 z-40 h-[70vh] border-t border-rule bg-sheet shadow-2xl">
      <div className="flex items-center justify-between border-b border-rule px-4 py-2 text-sm">
        <span>Page {target?.page}</span>
        <button onClick={onClose} className="font-medium text-pen">
          Close
        </button>
      </div>
      <div className="h-[calc(70vh-41px)]">
        <Reader paper={paper} target={target} />
      </div>
    </div>
  );
}

function Reader({ paper, target }: { paper: Paper; target: PdfTarget }) {
  const url = useAsync(paper.pdf_path ? `pdf:${paper.pdf_path}` : null, () => pdfUrl(paper.pdf_path!));
  const pages = useAsync(!paper.pdf_path || url.error ? `pages:${paper.id}` : null, () => getPages(paper.id));
  if (paper.pdf_path && !url.error) {
    if (!url.data) {
      return (
        <div className="flex h-full items-center justify-center text-ink-3">
          <Spinner />
        </div>
      );
    }
    return <PdfViewer url={url.data} target={target} />;
  }
  if (!pages.data) {
    return (
      <div className="flex h-full items-center justify-center text-ink-3">
        <Spinner />
      </div>
    );
  }
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 border-b border-rule px-6 py-2 text-sm text-ink-3">
        <FileText className="size-4" /> {paper.source === "semantic_scholar" ? "Only the abstract is openly available for this paper." : "Extracted text"}
      </div>
      <div className="min-h-0 flex-1">
        <TextViewer pages={pages.data} target={target} />
      </div>
    </div>
  );
}

function ReportTab({ paper, onOpen }: { paper: Paper; onOpen: (c: Citation) => void }) {
  const cached = useAsync(`report:${paper.id}`, () => apiGet<Report | null>(`/v1/papers/${paper.id}/report`));
  const job = useAgentJob<Report>();
  const [report, setReport] = useState<Report | null>(null);
  const shown = report ?? cached.data ?? null;

  const write = async (refresh = false) => {
    const out = await job.run(`/v1/papers/${paper.id}/report`, { refresh });
    if (out) setReport(out);
  };

  if (cached.loading && !shown) return <Skeleton className="h-64" />;
  if (cached.error) return <ErrorNote error={cached.error} onRetry={cached.reload} />;
  if (job.running || job.parts.length) {
    return (
      <div className="space-y-4">
        <JobControls job={job} />
        <AgentFlow kind="report" state={job.flow} message={job.message} />
        <p className="text-sm text-ink-3">Sections are saved as they finish.</p>
        <PartialEvidence parts={job.parts} open={onOpen} />
        <ErrorNote error={job.error} onRetry={() => write()} />
      </div>
    );
  }
  if (!shown) {
    return (
      <div className="py-6">
        <h2 className="text-lg font-semibold">A checked summary of this paper</h2>
        <p className="mt-2 max-w-[60ch] text-ink-2">
          Agents plan the report, extract the methods, datasets and results, write each section from the paper&apos;s own passages, and fact-check every
          sentence. Anything the paper doesn&apos;t support is left out.
        </p>
        <Button className="mt-5" onClick={() => write()}>
          Write the report
        </Button>
        <div className="mt-4">
          <ErrorNote error={job.error} />
        </div>
      </div>
    );
  }
  // demo-library reports are shared by everyone, so only your own papers offer a rewrite
  return <><ErrorNote error={job.error}/><ReportView report={shown} onOpen={onOpen} onRefresh={paper.is_public ? undefined : () => write(true)} refreshing={job.running} /></>;
}

function RelatedTab({ paper }: { paper: Paper }) {
  const { user } = useAuth();
  const { mine } = useProjects();
  const [kind, setKind] = useState<"related" | "citations" | "references">("related");
  const ownProject = paper.owner === user?.id ? paper.project_id : undefined;
  const [target, setTarget] = useState<string | undefined>(ownProject ?? mine[0]?.id);
  const res = useAsync(`discover:${paper.id}:${kind}`, () => apiGet<{ papers: ScholarPaper[] }>(`/v1/papers/${paper.id}/discover?kind=${kind}&limit=15`));
  const project = useAsync(target ? `p:${target}` : null, () => getProject(target!));
  return (
    <div>
      <Tabs
        value={kind}
        onChange={setKind}
        items={[
          { value: "related", label: "Similar" },
          { value: "citations", label: "Cited by" },
          { value: "references", label: "References" },
        ]}
      />
      {mine.length > 0 && (
        <label className="mt-4 flex items-center gap-2 text-sm text-ink-2">
          Add papers to
          <select value={target} onChange={(e) => setTarget(e.target.value)} className="rounded border border-rule-2 bg-sheet px-2 py-1">
            {mine.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <div className="mt-2">
        {res.loading && (
          <div className="space-y-3 pt-3">
            <Skeleton className="h-16" />
            <Skeleton className="h-16" />
          </div>
        )}
        {res.error && (
          <div className="pt-3">
            <ErrorNote error={res.error} onRetry={res.reload} />
          </div>
        )}
        {res.data &&
          (res.data.papers.length ? (
            <ul>
              {res.data.papers.map((s) => (
                <ScholarRow key={s.s2_id} p={s} projectId={project.data ? target : undefined} />
              ))}
            </ul>
          ) : (
            <p className="pt-4 text-ink-3">Semantic Scholar has no {kind === "related" ? "similar papers" : kind === "citations" ? "citing papers" : "references"} for this paper.</p>
          ))}
      </div>
    </div>
  );
}

function AboutTab({ paper }: { paper: Paper }) {
  const links = [
    paper.arxiv_id && { href: `https://arxiv.org/abs/${encodeURIComponent(paper.arxiv_id)}`, label: `arXiv ${paper.arxiv_id}` },
    paper.doi && { href: `https://doi.org/${encodeURIComponent(paper.doi).replace(/%2F/g, "/")}`, label: `DOI ${paper.doi}` },
    paper.s2_id && { href: `https://www.semanticscholar.org/paper/${encodeURIComponent(paper.s2_id)}`, label: "Semantic Scholar" },
  ].filter(Boolean) as { href: string; label: string }[];
  return (
    <div className="space-y-6">
      {paper.abstract ? (
        <section>
          <h2 className="mb-2 text-base font-semibold">Abstract</h2>
          <p className="prose-read">{paper.abstract}</p>
        </section>
      ) : (
        <p className="text-ink-3">No abstract was found in this paper.</p>
      )}
      <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[8rem_1fr]">
        <dt className="text-ink-3">Authors</dt>
        <dd>{paper.authors.join(", ") || "Unknown"}</dd>
        <dt className="text-ink-3">Pages</dt>
        <dd>
          {paper.n_pages} pages, {paper.n_chunks} indexed passages
        </dd>
        {paper.keywords.length > 0 && (
          <>
            <dt className="text-ink-3">Distinctive terms</dt>
            <dd>{paper.keywords.join(", ")}</dd>
          </>
        )}
        {links.length > 0 && (
          <>
            <dt className="text-ink-3">Links</dt>
            <dd className="flex flex-wrap gap-x-4 gap-y-1">
              {links.map((l) => (
                <a key={l.href} href={l.href} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-pen hover:underline">
                  {l.label} <ExternalLink className="size-3" />
                </a>
              ))}
            </dd>
          </>
        )}
      </dl>
    </div>
  );
}
