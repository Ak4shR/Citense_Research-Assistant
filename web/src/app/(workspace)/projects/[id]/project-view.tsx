"use client";

import {Overview} from "@/components/overview";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { BookMarked, CircleAlert, Columns3, MessageSquareText, MoreHorizontal, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { apiDelete, apiGet } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { deleteProject, getProject, listPapers, listReviews, renameProject } from "@/lib/data";
import { useAsync, useInterval } from "@/lib/hooks";
import { PartialEvidence } from "@/components/partial-evidence";
import { JobControls } from "@/components/job-controls";
import { useAgentJob } from "@/lib/job";
import { useProjects } from "@/lib/projects";
import type { Citation, LiteratureReview, Paper, ScholarPaper } from "@/lib/types";
import { AddPapersDialog } from "@/components/add-papers";
import { AgentFlow } from "@/components/agent-flow";
import { Chat } from "@/components/chat";
import { CiteDialog } from "@/components/cite-dialog";
import { CitedText } from "@/components/cited-text";
import { download, slug } from "@/components/report-view";
import { ScholarRow } from "@/components/scholar";
import { SourceDrawer } from "@/components/source-drawer";
import { Button, Dialog, EmptyState, ErrorNote, Field, Skeleton, StatusPill, Tabs, authorsLine, cx, inputClass, percent, timeAgo, useToast } from "@/components/ui";

type Tab = "papers" | "ask" | "review" | "discover";

export function ProjectView({ id }: { id: string }) {
  const { user } = useAuth();
  const { projects } = useProjects();
  const listed = projects.find((item) => item.id === id);
  const project = useAsync(listed ? null : `project:${id}`, () => getProject(id));
  const papers = useAsync(`papers:${id}`, () => listPapers(id));
  const [draft, setDraft] = useState<{ question: string; submit: boolean } | null>(null);
  const [tab, setTab] = useState<Tab>("papers");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [adding, setAdding] = useState(false);
  const [citing, setCiting] = useState(false);
  const [editing, setEditing] = useState(false);
  const [source, setSource] = useState<{ c: Citation; evidence?: string } | null>(null);
  const router = useRouter();

  const p = listed ?? project.data;
  const own = Boolean(p && user && p.owner === user.id);
  const list = useMemo(() => papers.data ?? [], [papers.data]);
  const ready = list.filter((x) => x.status === "ready");
  const processing = list.some((x) => x.status === "processing");
  useInterval(() => void papers.reload(), processing ? 4000 : null);

  if (project.loading && !p) {
    return (
      <div className="mx-auto max-w-5xl space-y-4 px-6 py-10">
        <Skeleton className="h-8 w-72" />
        <Skeleton className="h-40" />
      </div>
    );
  }
  if (project.error) return <ErrorNote error={project.error} onRetry={project.reload} />;
  if (!p) return <EmptyState title="This project doesn't exist or isn't shared with you." action={<Link href="/library" className="font-medium text-pen">Back to projects</Link>} />;

  const selectedIds = [...selected].filter((x) => ready.some((r) => r.id === x));
  return (
    <div data-view={tab} className="project-space mx-auto flex min-h-screen max-w-7xl flex-col px-4 pt-8 lg:px-10">
      <header className="flex flex-wrap items-start justify-between gap-4 project-mast">
        <div className="min-w-0 lg:max-w-[66%]">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="font-serif text-3xl sm:text-[2.65rem] tracking-tight">{p.is_public?p.name.replace(/ \(demo\)$/i,""):p.name}</h1>
            {p.is_public && <StatusPill status="info">Demo, read-only</StatusPill>}
            {own && (
              <button onClick={() => setEditing(true)} aria-label="Edit project" className="rounded p-1 text-ink-3 hover:bg-pen-wash hover:text-ink">
                <Pencil className="size-4" />
              </button>
            )}
          </div>
          {tab !== "ask" && p.description && <p className="mt-1 max-w-[70ch] text-ink-2">{p.description}</p>}
        </div>
        {tab === "papers" && !selectedIds.length && ready.length >= 2 && ready.length <= 6 && (
          <Button variant="ghost" onClick={() => setSelected(new Set(ready.map(x => x.id)))}>
            <Columns3 size={16} /> Select all to compare
          </Button>
        )}
        {own && (
          <Button onClick={() => setAdding(true)}>
            <Plus className="size-4" /> Add papers
          </Button>
        )}
      </header>

      <Tabs
        className="mt-6 project-tabs"
        value={tab}
        onChange={v=>{setDraft(null);setTab(v)}}
        items={[
          { value: "papers", label: "Overview" },
          { value: "ask", label: "Ask" },
          { value: "review", label: "Literature review" },
          { value: "discover", label: "Find papers" },
        ]}
      />

      <div className={cx("flex-1 py-6", tab === "ask" && "flex min-h-0 flex-col")}>
        {tab === "papers" && (
          <Overview key={id+ready.map(x=>x.id).join()} project={p} papers={list} open={c=>setSource({c})} ask={(question, submit = false) => {
            setDraft({ question, submit });
            setSelected(new Set());
            setTab("ask");
          }}>
          {(items, reported)=><PapersTab
            reported={reported}
            onAskPaper={paperId => {
              setDraft(null);
              setSelected(new Set([paperId]));
              setTab("ask");
            }}
            papers={items}
            loading={papers.loading && !papers.data}
            error={papers.error}
            own={own}
            selected={selected}
            setSelected={setSelected}
            onAdd={() => setAdding(true)}
            onDiscover={() => setTab("discover")}
            onChanged={() => papers.reload()}
          />}</Overview>
        )}
        {tab === "ask" &&
          (ready.length ? (
            <div className="ask-desk flex flex-col h-[calc(100dvh-16rem)] min-h-[420px]">
              {selectedIds.length > 0 && (
                <p className="mb-2 text-sm text-ink-3">
                  Asking about {selectedIds.length} selected {selectedIds.length === 1 ? "paper" : "papers"}.{" "}
                  <button className="text-pen underline" onClick={() => setSelected(new Set())}>
                    Ask about all papers instead
                  </button>
                </p>
              )}
              <Chat
                initialQuestion={draft?.question}
                onSubmitted={draft?.submit ? () => setDraft(null) : undefined}
                key={selectedIds.join(",")}
                projectId={id}
                paperIds={selectedIds}
                onOpenSource={(c, evidence) => setSource({ c, evidence })}
                suggestions={suggestionsFor(p.name)}
                placeholder={`Ask about ${selectedIds.length ? "the selected papers" : `all ${ready.length} papers`}`}
              />
            </div>
          ) : (
            <EmptyState title="No papers to ask about yet">Add a paper first. Answers only use the papers in this project.</EmptyState>
          ))}
        {tab === "review" && <ReviewTab projectId={id} projectName={p.name} papers={ready} selectedIds={selectedIds} />}
        {tab === "discover" && <DiscoverTab projectId={own ? id : undefined} defaultQuery={p.is_public ? "retrieval-augmented generation" : p.name} onAdded={() => papers.reload()} />}
      </div>

      {selectedIds.length > 0 && tab === "papers" && (
        <div className="sticky bottom-4 z-20 mx-auto mb-4 flex flex-wrap items-center gap-2 rounded-full border border-rule bg-sheet px-4 py-2 shadow-lg">
          <span className="pr-2 text-sm text-ink-2">{selectedIds.length} selected</span>
          <Button size="sm" disabled={selectedIds.length < 2 || selectedIds.length > 6} title="Compare 2 to 6 papers" onClick={() => router.push(`/compare?ids=${selectedIds.join(",")}`)}>
            <Columns3 className="size-4" /> Compare
          </Button>
          <Button size="sm" variant="secondary" onClick={() => setTab("ask")}>
            <MessageSquareText className="size-4" /> Ask
          </Button>
          <Button size="sm" variant="secondary" onClick={() => setCiting(true)}>
            <BookMarked className="size-4" /> Cite
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setSelected(new Set())}>
            Clear
          </Button>
        </div>
      )}

      {own && <AddPapersDialog open={adding} onClose={() => setAdding(false)} projectId={id} onAdded={() => void papers.reload()} />}
      <CiteDialog open={citing} onClose={() => setCiting(false)} paperIds={selectedIds} />
      <SourceDrawer citation={source?.c ?? null} evidence={source?.evidence} onClose={() => setSource(null)} />
      {own && (
        <EditProjectDialog
          open={editing}
          onClose={() => setEditing(false)}
          project={p}
          onSaved={() => project.reload()}
          onDeleted={() => router.replace("/library")}
        />
      )}
    </div>
  );
}

function suggestionsFor(name: string): string[] {
  if (/retrieval|rag/i.test(name)) {
    return [
      "How does retrieval-augmented generation reduce hallucination?",
      "Compare dense passage retrieval with BM25.",
      "What are the main limitations reported?",
    ];
  }
  return ["What problem do these papers address?", "Which methods and datasets are used?", "What limitations do the authors report?"];
}

/* ------------------------------------------------------------------ papers */
function PapersTab({
  reported,
  onAskPaper,
  papers,
  loading,
  error,
  own,
  selected,
  setSelected,
  onAdd,
  onDiscover,
  onChanged,
}: {
  reported?: ReadonlySet<string>;
  onAskPaper: (id: string) => void;
  papers: Paper[];
  loading: boolean;
  error: Error | null;
  own: boolean;
  selected: Set<string>;
  setSelected: (s: Set<string>) => void;
  onAdd: () => void;
  onDiscover: () => void;
  onChanged: () => void;
}) {
  const [filter, setFilter] = useState("");
  const toast = useToast();
  const demoId = useProjects().demo[0]?.id;
  const shown = papers.filter((p) => !filter || `${p.title} ${p.authors.join(" ")} ${p.keywords.join(" ")}`.toLowerCase().includes(filter.toLowerCase()));
  const toggle = (id: string) => {
    const s = new Set(selected);
    if (s.has(id)) s.delete(id);
    else s.add(id);
    setSelected(s);
  };
  if (loading) return <Skeleton className="h-48" />;
  if (error) return <ErrorNote error={error} onRetry={onChanged} />;
  if (!papers.length) {
    return (
      <EmptyState
        title="Add your first paper"
        footer={
          own && demoId ? (
            <>
              New here?{" "}
              <Link href={`/projects/${demoId}`} className="font-medium text-pen underline underline-offset-2">
                Try the demo library
              </Link>{" "}
              to see reports, answers and comparisons on five well-known papers.
            </>
          ) : null
        }
        action={
          own ? (
            <>
              <Button onClick={onAdd}>
                <Plus className="size-4" /> Add papers
              </Button>
              <Button variant="secondary" onClick={onDiscover}>
                <Search className="size-4" /> Find papers
              </Button>
            </>
          ) : null
        }
      >
        Upload PDFs, paste arXiv links, or search Semantic Scholar. Each paper is read, split into passages and indexed so answers can cite the exact page.
      </EmptyState>
    );
  }
  return (
    <div>
      {papers.length > 6 && (
        <div className="mb-3 max-w-xs">
          <label className="sr-only" htmlFor={papers[0].id+"-filter"}>
            Filter papers
          </label>
          <input id={papers[0].id+"-filter"} className={inputClass} placeholder="Filter by title, author or keyword" value={filter} onChange={(e) => setFilter(e.target.value)} />
        </div>
      )}
      <ul className="divide-y divide-rule rounded-[var(--radius-panel)] border border-rule bg-sheet">
        {shown.map((p) => (
          <li key={p.id} className="source-row flex items-start gap-3 px-4 py-3.5">
            <span className="source-spine" aria-hidden="true">{Array.from(p.title.trim())[0]}</span>
            <input
              type="checkbox"
              id={`select-${p.id}`}
              aria-label={`Select ${p.title}`}
              className="mt-1.5 size-4 accent-[var(--color-pen)]"
              checked={selected.has(p.id)}
              disabled={p.status !== "ready"}
              onChange={() => toggle(p.id)}
            />
            <div className="min-w-0 flex-1">
              {p.status === "ready" ? (
                <Link href={`/papers/${p.id}`} className="font-medium leading-snug text-ink hover:text-pen">
                  {p.title}
                </Link>
              ) : (
                <span className="font-medium leading-snug text-ink-2">{p.title}</span>
              )}
              <div className="mt-0.5 text-sm text-ink-3">
                {authorsLine(p.authors)}
                {p.year ? `, ${p.year}` : ""}
                {p.venue ? `. ${p.venue}` : ""}
              </div>
              {p.status === "processing" && <div className="mt-1 text-sm text-pen">Reading and indexing…</div>}
              {p.status === "failed" && (
                <div className="mt-1 flex items-center gap-1 text-sm text-bad">
                  <CircleAlert className="size-3.5" /> {p.error ?? "Processing failed"}
                </div>
              )}
              {p.keywords.length > 0 && papers.length < 5 && <div className="mt-1.5 text-sm text-ink-2">{p.keywords.slice(0, 5).join(", ")}</div>}
              {p.status === "ready" && (
                <div className="source-actions">
                  {reported && (reported.has(p.id)
                    ? <Link href={`/papers/${p.id}`} aria-label={`Report ready for ${p.title}`}>Report ready</Link>
                    : <span>No report yet</span>)}
                  <button aria-label={`Ask about ${p.title}`} onClick={() => onAskPaper(p.id)}>Ask</button>
                  <label htmlFor={`select-${p.id}`}>{selected.has(p.id) ? "Selected" : "Compare"}</label>
                </div>
              )}
            </div>
            <div className="flex shrink-0 items-center gap-3 text-sm text-ink-3">
              <span className="hidden sm:inline">{sourceLabel(p)}</span>
              {own && <RowMenu paper={p} onDeleted={() => (toast("Paper deleted"), onChanged())} />}
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
}

function sourceLabel(p: Paper) {
  if (p.source === "arxiv") return `arXiv ${p.arxiv_id ?? ""}`;
  if (p.source === "semantic_scholar") return p.pdf_path ? "Open access" : "Abstract only";
  if (p.source === "text") return "Pasted text";
  return `${p.n_pages} pages`;
}

function RowMenu({ paper, onDeleted }: { paper: Paper; onDeleted: () => void }) {
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  return (
    <div className="relative">
      <button onClick={() => setOpen((o) => !o)} aria-label={`Actions for ${paper.title}`} className="rounded p-1 hover:bg-pen-wash hover:text-ink">
        <MoreHorizontal className="size-4" />
      </button>
      {open && (
        <div className="absolute right-0 top-8 z-20 w-40 rounded-[var(--radius-control)] border border-rule bg-sheet py-1 shadow-lg" onMouseLeave={() => setOpen(false)}>
          <button onClick={() => (setOpen(false), setConfirming(true))} className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-sm text-bad hover:bg-bad-wash">
            <Trash2 className="size-4" /> Delete paper
          </button>
        </div>
      )}
      <Dialog open={confirming} onClose={() => setConfirming(false)} title="Delete this paper?">
        <p className="text-ink-2">
          <span className="font-medium text-ink">{paper.title}</span> will be removed with its PDF, report and passages. Conversations that cited it keep
          their text. This can&apos;t be undone.
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setConfirming(false)}>
            Cancel
          </Button>
          <Button
            variant="danger"
            busy={busy}
            onClick={async () => {
              setBusy(true);
              try {
                await apiDelete(`/v1/papers/${paper.id}`);
                setConfirming(false);
                onDeleted();
              } catch (e) {
                toast((e as Error).message, "bad");
              } finally {
                setBusy(false);
              }
            }}
          >
            Delete paper
          </Button>
        </div>
      </Dialog>
    </div>
  );
}

/* ------------------------------------------------------------------ review */
function ReviewTab({ projectId, projectName, papers, selectedIds }: { projectId: string; projectName: string; papers: Paper[]; selectedIds: string[] }) {
  const [topic, setTopic] = useState("");
  const [sections, setSections] = useState(4);
  const [current, setCurrent] = useState<{ id?: string; review: LiteratureReview } | null>(null);
  const [active, setActive] = useState<number | null>(null);
  const [source, setSource] = useState<Citation | null>(null);
  const job = useAgentJob<{ id: string | null; review: LiteratureReview }>();
  const past = useAsync(`reviews:${projectId}`, () => listReviews(projectId).catch(() => []));

  if (!papers.length) return <EmptyState title="Add papers to write a review">The review is written only from this project&apos;s papers.</EmptyState>;
  const review = current?.review;
  return (
    <div className="grid gap-8 lg:grid-cols-[1fr_15rem]">
      <div className="min-w-0">
        <form
          className="space-y-3"
          onSubmit={async (e) => {
            e.preventDefault();
            const out = await job.run("/v1/review", {
              topic,
              project_id: selectedIds.length ? undefined : projectId,
              paper_ids: selectedIds.length ? selectedIds : undefined,
              sections,
            });
            if (out) {
              setCurrent({ id: out.id ?? undefined, review: out.review });
              void past.reload();
            }
          }}
        >
          <Field label="Review topic" hint={`Planned, written and fact-checked from ${selectedIds.length || papers.length} papers. Takes one to three minutes.`}>
            <input disabled={job.running} className={inputClass} value={topic} onChange={(e) => setTopic(e.target.value)} maxLength={300} placeholder={`e.g. ${/retrieval|rag/i.test(projectName) ? "How retrieval improves factuality in language models" : "Main approaches and open problems"}`} />
          </Field>
          <div className="flex items-center gap-3">
            <label className="text-sm text-ink-2">
              Sections{" "}
              <select disabled={job.running} value={sections} onChange={(e) => setSections(Number(e.target.value))} className="ml-1 rounded border border-rule-2 bg-sheet px-2 py-1">
                {[2, 3, 4, 5, 6].map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            <Button type="submit" busy={job.running} disabled={topic.trim().length < 3}>
              Write the review
            </Button>
          </div>
        </form>
        {(job.running || Object.keys(job.flow).length > 0) && !review && (
          <div className="mt-6">
            <AgentFlow kind="review" state={job.flow} message={job.message} />
          </div>
        )}
        <div className="mt-4">
          <JobControls job={job} />
          <PartialEvidence parts={job.parts} open={setSource} />
          <ErrorNote error={job.error} />
        </div>
        {review && (
          <article className="mt-8">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="mr-auto text-xl font-semibold">{review.topic}</h2>
              <StatusPill status={review.overall_faithfulness >= 0.8 ? "ok" : "warn"}>Average support {percent(review.overall_faithfulness)}</StatusPill>
              <Button variant="ghost" size="sm" onClick={() => download(`${slug(review.topic)}.md`, review.report_markdown)}>
                Download Markdown
              </Button>
            </div>
            <p className="mt-1 text-sm text-ink-3">
              {review.papers_cited} papers cited, {review.rounds} {review.rounds === 1 ? "round" : "rounds"} of fact-checking
            </p>
            {review.sections.map((s) => (
              <section key={s.title} className="mt-6">
                <h3 className="mb-2 text-base font-semibold">{s.title}</h3>
                {s.status === 'verified' && s.text ? (
                  <CitedText
                    text={s.text}
                    active={active}
                    onCite={(n) => {
                      const c = s.citations.find(ref => ref.marker === n);
                      if (c) {
                        setActive(n);
                        setSource(c);
                      }
                    }}
                  />
                ) : (
                  <p className="text-ink-3">Not enough evidence in these papers for this section.</p>
                )}
              </section>
            ))}
          </article>
        )}
        <SourceDrawer citation={source} onClose={() => setSource(null)} />
      </div>
      <aside>
        <h3 className="text-sm font-medium text-ink-3">Earlier reviews</h3>
        {!past.data?.length ? (
          <p className="mt-2 text-sm text-ink-3">None yet.</p>
        ) : (
          <ul className="mt-2 space-y-1">
            {past.data.map((r) => (
              <li key={r.id}>
                <button onClick={() => setCurrent({ id: r.id, review: r.data })} className={cx("w-full rounded px-2 py-1.5 text-left text-sm hover:bg-sheet", current?.id === r.id && "bg-sheet font-medium")}>
                  <span className="line-clamp-2">{r.topic}</span>
                  <span className="text-xs text-ink-3">{timeAgo(r.created_at)}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </aside>
    </div>
  );
}

/* ------------------------------------------------------------------ discover */
function DiscoverTab({ projectId, defaultQuery, onAdded }: { projectId?: string; defaultQuery: string; onAdded: () => void }) {
  const [q, setQ] = useState("");
  const [openOnly, setOpenOnly] = useState(false);
  const [results, setResults] = useState<ScholarPaper[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function search(e?: React.FormEvent) {
    e?.preventDefault();
    const query = q.trim() || defaultQuery;
    setBusy(true);
    setError(null);
    try {
      const out = await apiGet<{ papers: ScholarPaper[] }>(`/v1/search?${new URLSearchParams({ q: query, open_access: String(openOnly), limit: "15" })}`);
      setResults(out.papers);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="max-w-3xl">
      <form onSubmit={search} className="flex flex-wrap items-center gap-2">
        <label htmlFor="s2" className="sr-only">
          Search papers
        </label>
        <input id="s2" className={cx(inputClass, "min-w-0 flex-1")} value={q} onChange={(e) => setQ(e.target.value)} placeholder={`Search 200M+ papers, e.g. ${defaultQuery}`} />
        <Button type="submit" busy={busy}>
          <Search className="size-4" /> Search
        </Button>
        <label className="flex w-full items-center gap-2 text-sm text-ink-2">
          <input type="checkbox" className="accent-[var(--color-pen)]" checked={openOnly} onChange={(e) => setOpenOnly(e.target.checked)} /> Only papers with a free PDF
        </label>
      </form>
      {!projectId && <p className="mt-3 text-sm text-ink-3">The demo library is read-only. Open one of your projects to add papers you find.</p>}
      <div className="mt-4">
        <ErrorNote error={error} />
      </div>
      {results && (results.length ? <ul className="mt-2">{results.map((p) => <ScholarRow key={p.s2_id} p={p} projectId={projectId} onAdded={onAdded} />)}</ul> : <EmptyState title="No papers found">Try fewer or broader words.</EmptyState>)}
      {!results && !busy && <p className="mt-6 text-sm text-ink-3">Results come from Semantic Scholar. Papers on arXiv or with an open-access PDF are added in full; others with their abstract.</p>}
    </div>
  );
}

/* ------------------------------------------------------------------ edit */
function EditProjectDialog({
  open,
  onClose,
  project,
  onSaved,
  onDeleted,
}: {
  open: boolean;
  onClose: () => void;
  project: { id: string; name: string; description: string };
  onSaved: () => void;
  onDeleted: () => void;
}) {
  const [name, setName] = useState(project.name);
  const [description, setDescription] = useState(project.description);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const { reload } = useProjects();
  const toast = useToast();
  return (
    <Dialog open={open} onClose={onClose} title="Project settings">
      <form
        className="space-y-4"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          try {
            await renameProject(project.id, name.trim(), description.trim());
            await reload();
            onSaved();
            onClose();
            toast("Project saved");
          } catch (err) {
            toast((err as Error).message, "bad");
          } finally {
            setBusy(false);
          }
        }}
      >
        <Field label="Name">
          <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} maxLength={120} required />
        </Field>
        <Field label="Description">
          <textarea className={cx(inputClass, "min-h-20")} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={2000} />
        </Field>
        <div className="flex items-center justify-between gap-2 pt-2">
          {confirm ? (
            <Button
              type="button"
              variant="danger"
              onClick={async () => {
                await deleteProject(project.id);
                await reload();
                onDeleted();
              }}
            >
              Delete project and its papers
            </Button>
          ) : (
            <Button type="button" variant="ghost" className="text-bad" onClick={() => setConfirm(true)}>
              <Trash2 className="size-4" /> Delete project
            </Button>
          )}
          <Button type="submit" busy={busy}>
            Save
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
