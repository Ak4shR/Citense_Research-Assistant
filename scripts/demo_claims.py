"""Editorial demo captions paired with literal passage locators in the pinned public editions.
Order follows REPORT_OUTLINE. Omit sections whose evidence is inconclusive."""
CLAIMS = {
    "attention": [
        ("based solely on attention mechanisms", "The Transformer replaces recurrence and convolutions with attention."),
        ("dominant sequence transduction models", "The authors examine alternatives to recurrent and convolutional sequence models."),
        ("generalizes well to other tasks", "The authors also apply the Transformer to English constituency parsing."),
        ("sine and cosine functions", "Sinusoidal positional encodings represent word order."),
        ("We trained on the standard WMT", "Training includes the WMT 2014 English–German dataset."),
        ("Our model achieves 28.4", "The model scores 28.4 BLEU on WMT 2014 English–German translation."),
        ("We plan to extend the Transformer", "The authors propose extending the Transformer beyond text."),
    ],
    "rag": [
        ("general-purpose fine-tuning recipe", "RAG combines parametric and non-parametric memory for generation."),
        ("ability to access and precisely manipulate", "Pretrained language models have difficulty accessing and manipulating knowledge precisely."),
        ("We compare two RAG", "The paper compares retrieval conditioning per sequence and per token."),
        ("dense vector index of Wikipedia", "A neural retriever accesses an index of Wikipedia alongside a sequence-to-sequence model."),
        ("single Wikipedia dump", "The experiments use a single Wikipedia snapshot."),
        ("Our RAG models achieve", "The authors report strong results on open-domain question answering."),
        ("investigate if the two components", "Joint pretraining of the retriever and generator remains open."),
    ],
    "dpr": [
        ("practically implemented using dense", "DPR retrieves passages using dense representations alone."),
        ("relies on efficient passage retrieval", "Open-domain question answering needs efficient selection of candidate passages."),
        ("a small number of questions and passages", "The authors learn embeddings from relatively few question and passage examples."),
        ("simple dualencoder framework", "A dual encoder learns the dense representations."),
        ("Table 2 compares different passage", "The authors compare top-k accuracy on five question-answering datasets."),
        ("top-20 passage retrieval accuracy", "The dense retriever improves top-20 passage accuracy over LuceneBM25."),
        None,
    ],
    "colbert": [
        ("To tackle this, we present ColBERT", "ColBERT adapts BERT for efficient passage retrieval."),
        ("increase computational cost by orders", "Processing each query and document together makes neural ranking expensive."),
        ("introduces a late interaction", "Late interaction lets the system encode queries and documents separately."),
        ("We share a single BERT", "Query and document encoders share BERT."),
        ("MS MARCO Ranking", "The authors evaluate passage ranking on MS MARCO."),
        ("competitive with existing BERT", "ColBERT remains competitive with BERT rankers while running faster."),
        ("storing the embeddings on GPU", "Future work includes storing embeddings on the GPU when memory permits."),
    ],
    "selfrag": [
        ("called Self-Reflective", "Self-RAG combines retrieval with self-reflection to improve factuality."),
        ("indiscriminately retrieving", "Retrieving a fixed set of passages regardless of need can hurt response quality."),
        ("adaptively retrieves passages", "Self-RAG learns to retrieve on demand."),
        ("called reflection tokens", "Reflection tokens let the model assess retrieved text and its own output."),
        ("Our holistic evaluations on", "The evaluation spans six tasks and multiple metrics."),
        ("significantly outperforms LLMs", "The authors report improvements over larger models and conventional retrieval augmentation."),
        None,
    ],
}

METADATA = {
    "selfrag": {
        "title": "Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection",
        "authors": [
            "Akari Asai",
            "Zeqiu Wu",
            "Yizhong Wang",
            "Avirup Sil",
            "Hannaneh Hajishirzi"
        ],
        "year": 2023
    },
    "colbert": {
        "title": "ColBERT: Efficient and Effective Passage Search via Contextualized Late Interaction over BERT",
        "authors": [
            "Omar Khattab",
            "Matei Zaharia"
        ],
        "year": 2020
    },
    "dpr": {
        "title": "Dense Passage Retrieval for Open-Domain Question Answering",
        "authors": [
            "Vladimir Karpukhin",
            "Barlas Oğuz",
            "Sewon Min",
            "Patrick Lewis",
            "Ledell Wu",
            "Sergey Edunov",
            "Danqi Chen",
            "Wen-tau Yih"
        ],
        "year": 2020
    },
    "rag": {
        "title": "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
        "authors": [
            "Patrick Lewis",
            "Ethan Perez",
            "Aleksandra Piktus",
            "Fabio Petroni",
            "Vladimir Karpukhin",
            "Naman Goyal",
            "Heinrich Küttler",
            "Mike Lewis",
            "Wen-tau Yih",
            "Tim Rocktäschel",
            "Sebastian Riedel",
            "Douwe Kiela"
        ],
        "year": 2020
    },
    "attention": {
        "title": "Attention Is All You Need",
        "authors": [
            "Ashish Vaswani",
            "Noam Shazeer",
            "Niki Parmar",
            "Jakob Uszkoreit",
            "Llion Jones",
            "Aidan N. Gomez",
            "Łukasz Kaiser",
            "Illia Polosukhin"
        ],
        "year": 2017
    }
}
