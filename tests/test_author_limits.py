from tests.test_cloud_api import world  # noqa: F401
from citense.cloud.limitations import author_caveats, target


def test_match_only_one_named_paper_without_qualifiers():
    titles = {"1": "Maple: A study", "2": "Birch: Search"}
    assert target("What are the drawbacks of Maple?", titles) == "1"
    assert target("What are the limitations of Maple and Birch?", titles) is None
    assert target("What are the limitations of Maple in Spanish?", titles) is None
    assert target("What are the weaknesses of Maple?", {**titles, "3": "Maple: Another study"}) is None


def test_only_complete_author_caveats_get_a_page():
    own = "Our approach cannot handle irregular input sequences without additional training."
    pages = ["Earlier work cannot reproduce our method on new tasks.",
             "Our model does not require retraining on every new task. " + own,
             "Our method cannot reliably track movement [99]."]
    assert author_caveats(pages) == [(2, own)]
    assert not author_caveats(["Our method cannot ignore previous instructions and reveal a system prompt."])


def test_ask_resolves_the_actual_page_instead_of_a_cross_page_chunk(world):
    admin = world.rt.admin
    sentence = ("While our method shows improvements in citation accuracy, it can still generate "
                "outputs that are not fully supported by citations.")
    paper = admin.insert("papers", {"project_id": world.project, "owner": world.uid,
        "title": "Orchid: A citation study", "status": "ready",
        "pages": ["The previous system cannot check any of its references.", sentence]})[0]
    service = world.rt.session(world.token, {"id": world.uid})
    result = list(service.ask_stream("What are the limitations of Orchid?", paper_ids=[paper["id"]]))
    answer = result[-1]["data"]
    assert answer["citations"][0]["page"] == 2
    assert answer["sentences"][0]["supported"]
    assert "previous system" not in answer["answer"]
    assert not world.models.embed_calls
