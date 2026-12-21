from gtm import pipeline


def company(id, name, stage="Not started", priority="C", score=0, due=None, brief=None, founders=()):
    return {"id": id, "name": name, "stage": stage, "priority": priority, "score": score,
            "next_step_due": due, "brief": brief,
            "founder_list": [{"name": f} for f in founders]}


def test_actions_are_plain_language_and_ordered():
    cos = [
        company(1, "Orchardly", priority="A", score=60, founders=["Ines Duarte"]),
        company(2, "Kettlebrook", stage="Connected", priority="B", due="2026-12-20", founders=["Felix Moreau"]),
        company(3, "Quiet Co", stage="Parked", founders=["Someone"]),
        company(4, "NoFounder", priority="C"),
    ]
    actions = pipeline.next_best_actions(cos, today="2026-12-21")
    texts = [a["text"] for a in actions]
    # The overdue follow-up comes first, then priority A, and parked companies are skipped.
    assert texts == [
        "Send Felix Moreau at Kettlebrook a short, friendly message",
        "Follow Rosa Lindqvist at Brambleworks",
        "Find the founder of NoFounder",
    ]
    assert actions[0]["why"] == "Follow-up due 2026-12-20"
    assert "/research Orchardly" in actions[1]["why"]


def test_is_due():
    assert pipeline.is_due({"next_step_due": "2026-12-21", "stage": "Following"}, "2026-12-21")
    assert not pipeline.is_due({"next_step_due": "2026-12-22", "stage": "Following"}, "2026-12-21")
    assert not pipeline.is_due({"next_step_due": "2026-12-01", "stage": "Parked"}, "2026-12-21")
    assert not pipeline.is_due({"next_step_due": None, "stage": "Following"}, "2026-12-21")
