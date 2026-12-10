"""Distinctive keywords skip words that come from reference lists and links."""
from citense.agents.paper_intel import distinctive_keywords


def test_reference_noise_is_not_a_keyword():
    paper = ("retrieval augmented generation combines a retriever with a generator. " * 20
             + "References: https://www.aclweb.org/anthology/P19-1612 url www aclweb anthology proceedings " * 15)
    others = ["convolutional networks classify images of cats. " * 20, "speech recognition with transducers. " * 20]
    kws = distinctive_keywords(paper, others, k=6)
    assert kws and not {"www", "url", "aclweb", "anthology", "proceedings"} & set(" ".join(kws).split())
