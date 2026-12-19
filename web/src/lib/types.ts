export type Project = {
  id: string;
  owner: string | null;
  name: string;
  description: string;
  is_public: boolean;
  created_at: string;
  updated_at: string;
};

export type PaperStatus = "processing" | "ready" | "failed";

export type Paper = {
  id: string;
  owner: string | null;
  project_id: string;
  title: string;
  authors: string[];
  year: number | null;
  venue: string | null;
  abstract: string | null;
  source: "upload" | "arxiv" | "semantic_scholar" | "text";
  arxiv_id: string | null;
  doi: string | null;
  s2_id: string | null;
  url: string | null;
  pdf_path: string | null;
  n_pages: number;
  n_chunks: number;
  keywords: string[];
  status: PaperStatus;
  error: string | null;
  is_public: boolean;
  created_at: string;
};

export const PAPER_FIELDS =
  "id,owner,project_id,title,authors,year,venue,abstract,source,arxiv_id,doi,s2_id,url,pdf_path,n_pages,n_chunks,keywords,status,error,is_public,created_at";

export type Citation = {
  marker: number;
  chunk_id: string;
  doc_id: string;
  title: string;
  page: number;
  section: string;
  snippet: string;
  year: number | null;
};

export type SentenceCheck = {
  sentence: string;
  markers: number[];
  support: number;
  supported: boolean;
  evidence: string;
  entailment: number | null;
  contradiction: number | null;
  numbers_ok: boolean;
  reason: string;
  removed: boolean;
};

export type AnswerContext = {
  chunk_id: string;
  doc_id: string;
  title: string;
  page: number;
  section: string;
  text: string;
  score: number;
  cited: boolean;
};

export type Answer = {
  route?: "paper" | "help" | "library" | "small_talk" | "general" | "unclear";
  question: string;
  answer: string;
  citations: Citation[];
  sentences: SentenceCheck[];
  faithfulness: number;
  citation_coverage: number;
  status: "ok" | "low_support" | "insufficient" | "error" | string;
  warnings: string[];
  removed_sentences: number;
  search_queries: string[];
  contexts: AnswerContext[];
  model: string;
  latency_ms: Record<string, number>;
};

export type ReviewSection = {
  title: string;
  question: string;
  text: string;
  citations: Citation[];
  faithfulness: number;
  status: "pending" | "verified" | "retry" | "insufficient";
  attempts: number;
  removed_sentences: number;
  warnings: string[];
};

export type AgentStep = { agent: string; action: string; detail: string; ms: number };

export type ResultRecord = {
  method: string;
  dataset: string;
  metric: string;
  value: number;
  higher_is_better: boolean;
  evidence: string;
  page: number | null;
  verified: boolean;
};

export type Extraction = {
  objective: string;
  methods: string[];
  datasets: string[];
  sample_size: number | null;
  key_findings: string[];
  limitations: string[];
  results: ResultRecord[];
  extractor: string;
};

export type Report = {
  doc_id: string;
  title: string;
  authors: string[];
  year: number | null;
  n_pages: number;
  sections: ReviewSection[];
  references: Citation[];
  extraction: Extraction | null;
  keywords: string[];
  overall_faithfulness: number;
  steps: AgentStep[];
  backend: string;
  latency_ms: number;
  report_markdown: string;
  warnings: string[];
  generator: string;
};

export type ComparisonCell = {
  aspect: string;
  doc_id: string;
  text: string;
  citations: Citation[];
  faithfulness: number;
  status: string;
};

export type ComparisonResult = {
  verified: boolean;
  paper: string;
  doc_id: string;
  method: string;
  dataset: string;
  metric: string;
  value: number;
  higher_is_better: boolean;
  page: number | null;
  evidence: string;
};

export type Comparison = {
  doc_ids: string[];
  titles: Record<string, string>;
  years: Record<string, number | null>;
  aspects: string[];
  cells: ComparisonCell[];
  summary: string;
  similarities: string[];
  differences: string[];
  best_for: { paper: string; use_when: string }[];
  synthesis_source: string;
  results: ComparisonResult[];
  datasets: Record<string, string[]>;
  methods: Record<string, string[]>;
  similarity: number[][];
  overall_faithfulness: number;
  steps: AgentStep[];
  backend: string;
  latency_ms: number;
  report_markdown: string;
};

export type LiteratureReview = {
  scope?: string[];
  notes?: boolean;
  topic: string;
  sections: ReviewSection[];
  report_markdown: string;
  references: Citation[];
  overall_faithfulness: number;
  papers_cited: number;
  rounds: number;
  steps: AgentStep[];
  latency_ms: number;
};

export type ScholarPaper = {
  s2_id: string;
  title: string;
  authors: string[];
  year: number | null;
  venue: string;
  abstract: string;
  tldr: string;
  arxiv_id: string | null;
  doi: string | null;
  citation_count: number;
  influential_citations: number;
  pdf_url: string | null;
  url: string;
  context: string;
};

export type AgentEvent = {
  node: string;
  status: "running" | "done" | "error";
  detail?: string;
  ms?: number;
  round?: number;
};

export type Conversation = {
  id: string;
  project_id: string;
  paper_id: string | null;
  title: string;
  updated_at: string;
};

export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  answer: Answer | null;
  created_at: string;
};
