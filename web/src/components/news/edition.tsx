"use client";

import { useRef, useState } from "react";
import { ArrowUpRight } from "lucide-react";
import { papers, controls, setting } from "./edition.json";
import "./edition.css";

type Paper = (typeof papers)[number];
type Source = { paper: Paper; page: number; label: string; text: string };
const tabs = ["Compare", "Report", "Ask", "Citation map", "Notes"] as const;
const last = papers[papers.length - 1];

function reading(paper: Paper, row = paper.row): Source {
  return { paper, page: paper.page, label: "Table " + paper.table + " · CNN/DailyMail", text: row };
}
function abstract(paper: Paper): Source {
  return { paper, page: 1, label: "Abstract", text: paper.anchor };
}
function scores(row: string) {
  return row.match(/\d+\.\d+/g) ?? [];
}
const experiments = [...controls, last.row];
const questions = [
  { q: "How does BART learn?", a: papers[0].summary, source: abstract(papers[0]) },
  {
    q: "Which variants use the same re-ranker?",
    a: "PGA and the internal baselines use the same BRIO models.",
    source: { ...reading(last), text: setting },
  },
  {
    q: "What was the energy cost?",
    a: "These excerpts do not report energy use. Check the full papers before drawing a conclusion.",
    source: null,
  },
];

export function Edition({ full = false }: { full?: boolean }) {
  const proof = useRef<HTMLElement>(null);
  const [tab, setTab] = useState<(typeof tabs)[number]>("Compare");
  const [source, setSource] = useState<Source | null>(reading(papers[0]));
  const [chart, setChart] = useState(false);
  const [ids, setIds] = useState(papers.map((p) => p.id));
  const [question, setQuestion] = useState(0);
  const selected = papers.filter((p) => ids.includes(p.id));
  const show = (s: Source | null) => {
    setSource(s);
    if (window.matchMedia("(max-width: 780px)").matches) proof.current?.focus();
  };
  const cite = (s: Source, label: string) => (
    <button type="button" aria-pressed={source?.text === s.text} onClick={() => show(s)} className="proof-link">
      {label}
    </button>
  );
  const paper = source?.paper ?? last;
  return (
    <section className="edition" aria-label="News summarization demo">
      <div className="ed-menu" role="group" aria-label="Demo view">
        {tabs.map((t) => (
          <button
            key={t}
            aria-pressed={tab === t}
            onClick={() => {
              setTab(t);
              if (t === "Compare") setSource(reading(selected.at(-1) ?? last));
              if (t === "Ask") setSource(questions[question].source);
              if (t === "Report" || t === "Notes") setSource(abstract(paper));
              if (t === "Citation map")
                setSource({ ...reading(last), label: "Citation to BRIO", text: last.linkText! });
            }}
          >
            {t}
          </button>
        ))}
      </div>
      <div className="ed-body">
        <div className="ed-results">
          {tab === "Compare" && (
            <>
              <div className="ed-head">
                <h2>News summarization</h2>
                <button
                  className="ed-switch"
                  onClick={() => {
                    setChart(!chart);
                    setSource(reading(chart ? (selected.at(-1) ?? last) : last));
                  }}
                >
                  {chart ? "All studies" : "Controlled chart"}
                </button>
              </div>
              {chart ? (
                <>
                  <p>Adams et al. · CNN/DailyMail · ROUGE-2 F1</p>
                  <div className="ed-bars">
                    {experiments.map((row) => {
                      const value = scores(row)[1];
                      return (
                        <button key={row} aria-pressed={source?.text === row} onClick={() => show(reading(last, row))}>
                          <span>{row.split(/[†‡]| \d/)[0]}</span>
                          <span className="ed-track">
                            <i style={{ width: value + "%" }} />
                          </span>
                          <b>{value}</b>
                        </button>
                      );
                    })}
                  </div>
                  <details>
                    <summary>View as table</summary>
                    <table>
                      <thead>
                        <tr>
                          <th>Decoding</th>
                          <th>ROUGE-2 F1</th>
                        </tr>
                      </thead>
                      <tbody>
                        {experiments.map((row) => (
                          <tr key={row}>
                            <th>{row.split(/[†‡]| \d/)[0]}</th>
                            <td>{cite(reading(last, row), scores(row)[1])}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </details>
                  <p>
                    Scale 0–100. {cite({ ...reading(last), text: setting }, "Same BRIO re-rankers")} across these four
                    runs.
                  </p>
                </>
              ) : (
                <>
                  <p>CNN/DailyMail · Reported ROUGE scores</p>
                  {full && (
                    <details>
                      <summary>Choose studies</summary>
                      {papers.map((p) => (
                        <label key={p.id} className="mr-4 inline-flex min-h-10 items-center gap-2">
                          <input
                            type="checkbox"
                            checked={ids.includes(p.id)}
                            disabled={ids.length === 1 && ids.includes(p.id)}
                            onChange={(e) => {
                              const next = e.target.checked ? [...ids, p.id] : ids.filter((id) => id !== p.id);
                              setIds(next);
                              setSource(reading(papers.find((item) => next.includes(item.id))!));
                            }}
                          />
                          {p.name}
                        </label>
                      ))}
                    </details>
                  )}
                  <table>
                    <thead>
                      <tr>
                        <th>Study</th>
                        <th>R-1</th>
                        <th>R-2</th>
                        <th>R-L</th>
                      </tr>
                    </thead>
                    <tbody>
                      {selected.map((p) => (
                        <tr key={p.id} data-current={source?.paper === p}>
                          <th scope="row">{cite(reading(p), p.name)}</th>
                          {scores(p.row).map((n, i) => (
                            <td key={i}>{cite(reading(p), n)}</td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <p>
                    Different training and decoding setups. Select a score to see the exact variant. Use the controlled
                    chart for a matched comparison.
                  </p>
                </>
              )}
            </>
          )}
          {tab === "Report" && (
            <>
              <h2>Paper report</h2>
              <div className="ed-options">
                {papers.map((p) => (
                  <button key={p.id} aria-pressed={paper === p} onClick={() => setSource(abstract(p))}>
                    {p.name}
                  </button>
                ))}
              </div>
              <h3>{paper.title}</h3>
              <p>{cite(abstract(paper), paper.summary)}</p>
              <p>CNN/DailyMail · {cite(reading(paper), "ROUGE-2: " + scores(paper.row)[1])}</p>
              <p>
                Scope: this excerpt covers the method and a benchmark result. It does not establish factual accuracy.
              </p>
            </>
          )}
          {tab === "Ask" && (
            <>
              <h2>Ask the papers</h2>
              <p>Choose a saved question.</p>
              <div className="ed-options">
                {questions.map((item, i) => (
                  <button
                    key={item.q}
                    aria-pressed={i === question}
                    onClick={() => {
                      setQuestion(i);
                      setSource(item.source);
                    }}
                  >
                    {item.q}
                  </button>
                ))}
              </div>
              <p>
                {questions[question].source
                  ? cite(questions[question].source!, questions[question].a)
                  : questions[question].a}
              </p>
            </>
          )}
          {tab === "Citation map" && (
            <>
              <h2>Citation map</h2>
              <p>Selected links from newer papers to earlier work.</p>
              <ol className="ed-chain">
                {papers
                  .slice(1)
                  .reverse()
                  .map((p) => (
                    <li key={p.id}>
                      {cite(
                        { paper: p, page: p.linkPage!, label: "Citation to " + p.cites, text: p.linkText! },
                        p.name + " → " + p.cites,
                      )}
                    </li>
                  ))}
              </ol>
            </>
          )}
          {tab === "Notes" && (
            <>
              <h2>Research notes</h2>
              <p>How the approaches differ</p>
              {papers.map((p) => (
                <p key={p.id}>{cite(abstract(p), p.summary)}</p>
              ))}
            </>
          )}
        </div>
        <aside ref={proof} tabIndex={-1} aria-live="polite" aria-label="Original evidence" className="ed-sheet">
          {source ? (
            <div key={source.text}>
              <p>
                {paper.by} · {paper.id.slice(0, 4)} · p. {source.page}
              </p>
              <h3>{paper.title}</h3>
              <p>{source.label}</p>
              <blockquote>
                <mark>{source.text}</mark>
              </blockquote>
              <a
                href={"https://aclanthology.org/" + paper.id + ".pdf#page=" + source.page}
                target="_blank"
                rel="noopener noreferrer"
              >
                Open in PDF <ArrowUpRight size={16} />
              </a>
            </div>
          ) : (
            <p>No evidence in this selection. No value reported.</p>
          )}
        </aside>
      </div>
      <p className="ed-credit">
        Curated excerpts · <a href="https://aclanthology.org/faq/copyright/">ACL Anthology</a> ·{" "}
        <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a> · Spacing normalized
      </p>
    </section>
  );
}
