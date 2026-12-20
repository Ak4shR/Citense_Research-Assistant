import type { Part } from "@/lib/job";
import type { Citation } from "@/lib/types";
import { CitedText } from "./cited-text";

export function PartialEvidence({ parts, open }: { parts: Part[]; open: (c: Citation) => void }) {
  if (!parts.length) return null;
  return (
    <div className="divide-y divide-rule" aria-label="Completed checks" role="region">
      {parts.map((part, index) => (
        <section key={index} className="py-3">
          <h3 className="font-semibold">
            {part.aspect && part.citations[0] && part.citations[0].title + " · "}
            {part.title ?? part.aspect}
          </h3>
          {part.status === "verified" && part.citations.length ? (
            <CitedText
              text={part.text}
              onCite={(n) => {
                const citation = part.citations.find((c) => c.marker === n);
                if (citation) open(citation);
              }}
            />
          ) : (
            <p className="text-ink-3">No supporting passage found.</p>
          )}
        </section>
      ))}
    </div>
  );
}
