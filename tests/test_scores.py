import pytest

import mock_api
import scores


def test_analyse_skips_absent_and_invalid():
    data = [
        {"name": "A", "scores": {"Maths": 80, "English": 60}},
        {"name": "B", "scores": {"Maths": 100, "English": None}},
        {"name": "C", "scores": {"Maths": 150, "English": "x"}},
    ]
    r = scores.analyse(data)
    assert r.student_averages == {"B": 100.0, "A": 70.0}
    assert r.class_average == 80.0  # (80 + 60 + 100) / 3
    assert r.subject_averages == {"Maths": 90.0, "English": 60.0}
    assert r.top_student == "B" and r.bottom_student == "A"
    assert len(r.skipped) == 4


def test_analyse_rejects_empty():
    with pytest.raises(ValueError):
        scores.analyse([{"name": "A", "scores": {"Maths": None}}])


def test_end_to_end_through_the_api(tmp_path):
    server, url = mock_api.start_in_background()
    try:
        students = scores.fetch_students(url)
    finally:
        server.shutdown()
    report = scores.analyse(students)
    assert len(report.student_averages) == 12
    assert report.top_student == "Tara"
    out = scores.plot(report, tmp_path / "chart.png")
    assert out.stat().st_size > 10_000
