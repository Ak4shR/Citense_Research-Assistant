def test_report_sections_cite_the_part_of_the_paper_that_answers_them():
    from citense.agents.paper_intel import focus_passages
    from citense.schemas import Chunk, RetrievedChunk

    def rc(i, section):
        return RetrievedChunk(chunk=Chunk(chunk_id=f"d:{i}", doc_id="d", index=i, text="x", section=section))

    found = [rc(1, "RELATED WORK"), rc(2, "APPENDIX"), rc(3, "MAIN RESULTS"), rc(4, "INTRODUCTION"),
             rc(5, "REFERENCES"), rc(6, "CONCLUSION")]
    picked = [c.chunk.section for c in focus_passages("Key contributions", found, 3)]
    assert picked == ["INTRODUCTION", "CONCLUSION", "MAIN RESULTS"]  # own text first, appendix last, others' work out
    assert [c.chunk.section for c in focus_passages("Key results", found, 2)] == ["MAIN RESULTS", "INTRODUCTION"]
    only_related = [rc(1, "RELATED WORK"), rc(2, "BACKGROUND")]
    assert len(focus_passages("Summary", only_related, 3)) == 2  # better something than nothing
