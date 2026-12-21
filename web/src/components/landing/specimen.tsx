"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, BadgeCheck, FileText } from "lucide-react";
import { controls, papers } from "../news/edition.json";
import "../news/edition.css";

const study = papers[papers.length - 1];
const rows = [...controls, study.row];
const points = rows.map(row => ({
  row,
  name: row.split(/[†‡]| \d/)[0],
  value: row.match(/\d+\.\d+/g)![1],
}));

export function ControlledPlot({ active, select }: { active?: string; select: (row: string) => void }) {
  return (
    <div className="point-plot">
      <p>ROUGE-2 F1 · Detail from 22–24</p>
      <div className="point-axis" aria-hidden="true"><span>22</span><span>23</span><span>24</span></div>
      {points.map(({ row, name, value }) => (
        <button key={row} aria-pressed={active === row} onClick={() => select(row)}>
          <span>{name}</span>
          <span className="point-track" aria-hidden="true">
            <i style={{left: Math.round((Number(value) - 22) * 5000) / 100 + "%"}} />
          </span>
          <b>{value}</b>
        </button>
      ))}
      <details>
        <summary>View as table</summary>
        <table>
          <thead><tr><th>Decoding</th><th>ROUGE-2 F1</th></tr></thead>
          <tbody>{points.map(({row, name, value}) => (
            <tr key={row}><th scope="row">{name}</th>
              <td><button className="proof-link" onClick={() => select(row)}>{value}</button></td>
            </tr>
          ))}</tbody>
        </table>
      </details>
    </div>
  );
}

function EvidenceLine() {
  const ref = useRef<SVGPathElement>(null);
  useEffect(() => {
    const path = ref.current;
    const figure = path?.closest("figure");
    const marker = figure?.querySelector(".proof-marker");
    const row = figure?.querySelector("tr[data-selected=true]");
    if (!path || !figure || !marker || !row) return;
    const draw = () => {
      if (figure.clientWidth < 730) return;
      const origin = figure.getBoundingClientRect();
      const a = marker.getBoundingClientRect();
      const b = row.getBoundingClientRect();
      const x = a.right - origin.left + 5;
      const y = a.top - origin.top + a.height / 2;
      const end = b.left - origin.left;
      const top = b.top - origin.top + b.height / 2;
      const mid = end - 48;
      path.setAttribute("d", `M${x} ${y} C${mid} ${y} ${mid} ${top} ${end} ${top}`);
    };
    const observer = new ResizeObserver(draw);
    observer.observe(figure);
    observer.observe(row);
    return () => observer.disconnect();
  }, []);
  return <svg className="evidence-line" aria-hidden="true"><path ref={ref} pathLength="1" /></svg>;
}

export function Specimen() {
  const [index, select] = useState(points.length - 1);
  const selected = points[index];
  const pdf = `https://aclanthology.org/${study.id}.pdf#page=${study.page}`;
  return (
    <figure className="specimen">
      <figcaption>
        <span className="study-label"><BadgeCheck size={19} /> Checked against {study.by}</span>
        <strong>Which method led on ROUGE‑2?</strong>
        <p key={selected.name} aria-live="polite">
          {index === points.length - 1 ? "Of the four methods shown, " : "For comparison, "}
          <mark>{selected.name.replace(" (ours)", "")} {index === points.length - 1 ? "led with" : "scored"} {selected.value}</mark>
          {" "}on CNN/DailyMail.{"\u00a0"}
          <a className="proof-marker" href={pdf} aria-label="1 · Open cited table on PDF page 7" target="_blank" rel="noopener noreferrer">1</a>
        </p>
        <small>Select a method to check its score.</small>
      </figcaption>
      <div className="paper-proof">
        <div><b>{study.by} · 2023</b>
          <a href={pdf} target="_blank" rel="noopener noreferrer"><FileText size={15} /> PDF <ArrowUpRight size={14} /></a>
        </div>
        <h2>{study.title}</h2>
        <small>Page {study.page} · Table {study.table} · CNN/DailyMail</small>
        <table>
          <caption className="sr-only">ROUGE-1, ROUGE-2 and ROUGE-L F1 by decoding method</caption>
          <thead><tr><th>Decoding</th><th>R-1</th><th>R-2</th><th>R-L</th></tr></thead>
          <tbody>{points.map(({row, name}, i) => (
            <tr key={row} data-selected={i === index}>
              <th scope="row"><button aria-pressed={i === index} onClick={() => select(i)}>{name}</button></th>
              {row.match(/\d+\.\d+[†‡]?/g)?.map((val, j) => <td key={j}>{val}</td>)}
            </tr>
          ))}</tbody>
        </table>
      </div>
      <EvidenceLine key={index} />
    </figure>
  );
}
