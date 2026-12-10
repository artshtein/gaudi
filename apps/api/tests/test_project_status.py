from app.domain.project_status import ORDER, ProjectStatus, step_for


def test_every_status_has_step_and_steps_never_go_back():
    prev = 0
    for st in ORDER:
        info = step_for(st)
        assert 1 <= info.index <= info.total == 5
        assert info.index >= prev
        assert info.status_label
        prev = info.index


def test_routes():
    assert step_for(ProjectStatus.plan_review).route == "plan/review"
    assert step_for(ProjectStatus.order_queued).route == "order"
