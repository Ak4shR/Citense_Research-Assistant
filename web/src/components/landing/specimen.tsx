"use client";

import { useState } from "react";
import { ArrowUpRight, ChartNoAxesCombined, FileText } from "lucide-react";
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

export function Specimen() {
  const [active, select] = useState(study.row);
  return (
    <figure className="specimen">
      <figcaption><ChartNoAxesCombined size={20}/> News summarization <span> CNN/DailyMail</span></figcaption>
      <ControlledPlot active={active} select={select}/>
      <div className="sample-proof" aria-live="polite">
        <a href={"https://aclanthology.org/"+study.id+".pdf#page="+study.page} target="_blank" rel="noopener noreferrer">
          <FileText size={16}/> {study.by} · Table {study.table}, p. {study.page} <ArrowUpRight size={16}/>
        </a>
        <p key={active}><mark>{active}</mark></p>
        <small>Original row · ROUGE-1, ROUGE-2, ROUGE-L</small>
      </div>
    </figure>
  );
}
