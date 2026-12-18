def test_report_sections_cite_the_part_of_the_paper_that_answers_them():
    from citense.agents.paper_intel import focus_passages
    from citense.schemas import Chunk, RetrievedChunk

    def rc(i, section):
        return RetrievedChunk(chunk=Chunk(chunk_id=f"d:{i}", doc_id="d", index=i, text="x", section=section))

    found = [rc(1, "RELATED WORK"), rc(2, "APPENDIX"), rc(3, "MAIN RESULTS"), rc(4, "ANALYSIS"),
             rc(5, "REFERENCES"), rc(6, "INTRODUCTION"), rc(7, "CONCLUSION")]
    picked = [c.chunk.section for c in focus_passages("Key contributions", found, 4)]
    # others' work is out; the reranker's best two stay; then the introduction and conclusion
    assert picked == ["APPENDIX", "MAIN RESULTS", "INTRODUCTION", "CONCLUSION"]
    limits = [rc(1, "APPENDIX"), rc(2, "ANALYSIS"), rc(3, "ANALYSIS"), rc(4, "CONCLUSION"), rc(5, "ANALYSIS")]
    assert [c.chunk.section for c in focus_passages("Limitations & future work", limits, 3)] == \
        ["APPENDIX", "ANALYSIS", "CONCLUSION"]  # a limitation kept in an appendix still gets through
    only_related = [rc(1, "RELATED WORK"), rc(2, "BACKGROUND")]
    assert len(focus_passages("Summary", only_related, 3)) == 2  # better something than nothing
