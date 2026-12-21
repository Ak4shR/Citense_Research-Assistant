"use client";

import { useCallback, useEffect, useEffectEvent, useRef, useState } from "react";
import { ArrowUp, History, Plus, Square } from "lucide-react";
import { ApiError, apiStream } from "@/lib/api";
import { listConversations, listMessages } from "@/lib/data";
import type { Answer, Citation, Conversation } from "@/lib/types";
import { AnswerChecks } from "./checks";
import { CitedText } from "./cited-text";
import { SourceList } from "./sources";
import { Button, ErrorNote, Spinner, timeAgo } from "./ui";

type Turn = { id: string; question: string; text: string; answer: Answer | null; stage?: string; papers?: number; error?: string };

/** The source sentence(s) that support the claims citing marker n (more precise than the whole passage). */
function evidenceFor(a: Answer, n: number): string | undefined {
  return a.sentences.find((s) => s.markers.includes(n) && !s.removed && s.evidence)?.evidence;
}

function completeAnswer(data: unknown): data is Answer {
  const a = data as Partial<Answer> | null;
  return !!a && typeof a.answer === "string" && !!a.answer.trim() && typeof a.status === "string"
    && Array.isArray(a.warnings) && a.warnings.every(w => typeof w === "string")
    && Array.isArray(a.citations) && a.citations.every(c => c && Number.isInteger(c.marker)
      && typeof c.doc_id === "string" && typeof c.title === "string" && typeof c.snippet === "string"
      && typeof c.section === "string" && Number.isInteger(c.page))
    && Array.isArray(a.sentences) && a.sentences.every(s => s && typeof s.sentence === "string"
      && Array.isArray(s.markers) && typeof s.evidence === "string" && typeof s.reason === "string");
}

const STAGE: Record<string, string> = {
  understanding: "Understanding your question…",
  searching: "Searching the papers…",
  writing: "Writing the answer…",
  checking: "Checking each sentence against its sources…",
  continuing: "First sentence checked. Finishing the answer…",
  checked: "Saving the checked answer…",
};

/**
 * Ask questions about a project or specific papers. Progress streams while the draft stays private. Unsupported
 * sentences are removed and each citation opens its passage. Give it a `key` per scope to start afresh.
 */
export function Chat({
  initialQuestion = "",
  onSubmitted,
  projectId,
  paperIds,
  paperId,
  onOpenSource,
  suggestions = [],
  placeholder = "Ask a question about these papers",
  showTitles = true,
}: {
  initialQuestion?: string;
  onSubmitted?: () => void;
  projectId?: string;
  paperIds?: string[];
  paperId?: string;
  onOpenSource: (c: Citation, evidence?: string) => void;
  suggestions?: string[];
  placeholder?: string;
  showTitles?: boolean;
}) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [conversation, setConversation] = useState<string | null>(null);
  const [history, setHistory] = useState<Conversation[]>([]);
  const [showHistory, setShowHistory] = useState(false);
  const [q, setQ] = useState(initialQuestion);
  const [busy, setBusy] = useState(false);
  const [active, setActive] = useState<{ turn: string; marker: number } | null>(null);
  const abort = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);

  const loadHistory = useCallback(async () => {
    try {
      setHistory(await listConversations(paperId ? { paperId } : { projectId }));
    } catch {
      /* history is optional */
    }
  }, [projectId, paperId]);

  useEffect(() => {
    let alive = true;
    listConversations(paperId ? { paperId } : { projectId })
      .then((h) => alive && setHistory(h))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [projectId, paperId]);

  useEffect(() => {
    end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length]);

  async function openConversation(id: string) {
    setShowHistory(false);
    const msgs = await listMessages(id);
    const out: Turn[] = [];
    for (const m of msgs) {
      if (m.role === "user") out.push({ id: m.id, question: m.content, text: "", answer: null });
      else if (out.length) {
        const t = out[out.length - 1];
        t.text = m.content;
        t.answer = m.answer;
      }
    }
    setTurns(out);
    setConversation(id);
  }

  // Only explicit form submissions carry a callback. A history item is an editable draft.
  const sendInitial = useEffectEvent(() => {
    if (!onSubmitted || !initialQuestion.trim()) return;
    onSubmitted();
    void ask(initialQuestion);
  });
  useEffect(() => {
    if (!onSubmitted) return;
    const timer = window.setTimeout(sendInitial, 0);
    return () => window.clearTimeout(timer);
  }, [onSubmitted]);

  async function ask(question: string) {
    question = question.trim();
    if (!question || busy) return;
    const id = crypto.randomUUID();
    setTurns((t) => [...t, { id, question, text: "", answer: null, stage: "understanding" }]);
    setQ("");
    setBusy(true);
    let received = false;
    const ctrl = new AbortController();
    abort.current = ctrl;
    const update = (fn: (t: Turn) => Turn) => setTurns((all) => all.map((t) => (t.id === id ? fn(t) : t)));
    try {
      await apiStream(
        "/v1/ask",
        { question, project_id: paperIds?.length ? undefined : projectId, paper_ids: paperIds?.length ? paperIds : undefined, conversation_id: conversation },
        (e) => {
          if (received) return;
          if (e.event === "meta") {
            const d = e.data as { conversation_id: string };
            if (!conversation) setConversation(d.conversation_id);
          } else if (e.event === "status") {
            const { stage, papers } = e.data as { stage: string; papers?: number };
            update((t) => ({ ...t, stage, papers }));
          } else if (e.event === "verified" && completeAnswer(e.data)) {
            const answer = e.data;
            const sentence = answer.sentences[0];
            if (answer.status === "ok" && answer.sentences.length === 1 && sentence.supported === true
                && sentence.removed === false && sentence.numbers_ok === true && sentence.markers.length
                && sentence.markers.every(n => answer.citations.some(c => c.marker === n))) {
              update(t => ({ ...t, answer, text: answer.answer, stage: "continuing" }));
            }
          } else if (e.event === "answer" && completeAnswer(e.data)) {
            const answer = e.data;
            received = true;
            update((t) => ({ ...t, answer, text: answer.answer, stage: undefined }));
          }
        },
        ctrl.signal,
      );
      if (!received) throw new ApiError("The answer was interrupted before verification finished.", 502);
      void loadHistory();
    } catch (err) {
      if (received) return; // The checked result arrived before a transport error.
      const msg = err instanceof DOMException && err.name === "AbortError" ? "Stopped." : err instanceof ApiError ? err.message : "Something went wrong.";
      update((t) => ({ ...t, stage: undefined, answer: null, text: "", error: msg }));
    } finally {
      setBusy(false);
      abort.current = null;
    }
  }

  return (
    <div className="question-thread flex h-full min-h-0 flex-col">
      <div className="flex items-center justify-between gap-2 pb-3">
        <div className="relative">
          <Button variant="ghost" size="sm" onClick={() => setShowHistory((s) => !s)} disabled={!history.length} aria-expanded={showHistory}>
            <History className="size-4" /> Previous conversations
          </Button>
          {showHistory && (
            <div className="absolute left-0 top-9 z-20 w-80 rounded-[var(--radius-panel)] border border-rule bg-sheet py-1 shadow-lg">
              {history.map((h) => (
                <button key={h.id} onClick={() => openConversation(h.id)} className="flex w-full items-baseline justify-between gap-3 px-3 py-2 text-left text-sm hover:bg-paper">
                  <span className="truncate">{h.title}</span>
                  <span className="shrink-0 text-xs text-ink-3">{timeAgo(h.updated_at)}</span>
                </button>
              ))}
            </div>
          )}
        </div>
        {turns.length > 0 && (
          <Button variant="ghost" size="sm" onClick={() => (setTurns([]), setConversation(null))} disabled={busy}>
            <Plus className="size-4" /> New conversation
          </Button>
        )}
      </div>

      <div className="min-h-0 flex-1 space-y-10 overflow-y-auto pb-6">
        {!turns.length && (
          <div className="pt-6">
            <p className="max-w-[60ch] text-ink-2">
              Answers only use these papers. Every sentence cites a passage you can open, and sentences the sources
              don&apos;t support are removed.
            </p>
            {suggestions.length > 0 && (
              <div className="starter-set mt-5 flex flex-wrap gap-2">
                {suggestions.map((s) => (
                  <button key={s} onClick={() => ask(s)} className="rounded-full border border-rule-2 bg-sheet px-3 py-1.5 text-left text-sm text-ink-2 hover:border-pen hover:text-pen">
                    {s}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        {turns.map((t) => (
          <article key={t.id} className="space-y-4">
            <h3 className="text-[17px] font-semibold leading-snug text-ink">{t.question}</h3>
            {t.stage && (
              <div role="status" className="flex items-center gap-2 text-sm text-ink-3">
                <Spinner className="size-4" />
                {t.stage === "searching" && t.papers
                  ? `Searching ${t.papers} ${t.papers === 1 ? "paper" : "papers"}…`
                  : STAGE[t.stage] ?? "Working…"}
              </div>
            )}
            {t.text && (
              <CitedText
                text={t.text}
                markers={t.answer ? t.answer.citations.map((c) => c.marker) : undefined}
                active={active?.turn === t.id ? active.marker : null}
                onCite={(n) => {
                  const c = t.answer?.citations.find((x) => x.marker === n);
                  if (!c) return;
                  setActive({ turn: t.id, marker: n });
                  onOpenSource(c, evidenceFor(t.answer!, n));
                }}
              />
            )}
            {t.error && <ErrorNote error={t.error} onRetry={!busy && t === turns.at(-1) ? () => void ask(t.question) : undefined} />}
            {t.answer && (
              <>
                {t.answer.warnings
                  .filter((w) => !/sentence|unsupported/i.test(w))
                  .slice(0, 2)
                  .map((w) => (
                    <p key={w} className="text-sm text-warn">
                      {w}
                    </p>
                  ))}
                {t.answer.route === "general" && !t.question.startsWith("General explanation: ") && (
                  <div className="flex flex-wrap gap-2">
                    <Button size="sm" disabled={busy} onClick={() => ask("General explanation: " + t.question)}>
                      General explanation
                    </Button>
                    <Button size="sm" variant="ghost" disabled={busy} onClick={() => ask("According to my papers, " + t.question)}>
                      Search my papers
                    </Button>
                  </div>
                )}
                <AnswerChecks sentences={t.answer.sentences} faithfulness={t.answer.faithfulness} removed={t.answer.removed_sentences} status={t.answer.status} />
                {t.answer.citations.length > 0 && (
                  <div>
                    <h4 className="mb-2 text-sm font-medium text-ink-3">Sources</h4>
                    <SourceList
                      citations={t.answer.citations}
                      sentences={t.answer.sentences}
                      active={active?.turn === t.id ? active.marker : null}
                      showTitles={showTitles}
                      onOpen={(c) => {
                        setActive({ turn: t.id, marker: c.marker });
                        onOpenSource(c, evidenceFor(t.answer!, c.marker));
                      }}
                    />
                  </div>
                )}
              </>
            )}
          </article>
        ))}
        <div ref={end} />
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          void ask(q);
        }}
        className="relative border-t border-rule pt-3"
      >
        <label htmlFor="ask" className="sr-only">
          Your question
        </label>
        <textarea
          id="ask"
          rows={2}
          value={q}
          maxLength={1000}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              void ask(q);
            }
          }}
          placeholder={placeholder}
          className="w-full resize-none rounded-[var(--radius-panel)] border border-rule-2 bg-sheet py-2.5 pl-3 pr-12 text-[15px] placeholder:text-ink-3 focus:border-pen focus:outline-none focus:ring-2 focus:ring-pen/20"
        />
        {busy ? (
          <button type="button" onClick={() => abort.current?.abort()} aria-label="Stop" className="absolute bottom-3.5 right-2 rounded-full bg-ink p-1.5 text-white">
            <Square className="size-3.5" />
          </button>
        ) : (
          <button type="submit" aria-label="Ask" disabled={!q.trim()} className="absolute bottom-3.5 right-2 rounded-full bg-pen p-1.5 text-white disabled:bg-rule-2">
            <ArrowUp className="size-4" />
          </button>
        )}
      </form>
    </div>
  );
}
