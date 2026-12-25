from unittest.mock import Mock, patch

import pytest

from src.cli import main
from src.sources.sample import sample_jobs


def page(job_id, cursor=None, stamp="today", title="Engineer"):
    response = Mock()
    response.json.return_value = {
        "sample": {"size": 2, "refreshed_at": stamp},
        "next_cursor": cursor,
        "jobs": [{"id": job_id, "organization": "Acme", "title": title,
                  "description_text": "Experience in security required", "url": "https://example.org"}],
    }
    return response


@patch("src.sources.sample.requests.get")
def test_compass_sample_is_separate_and_ranks_across_pages(get, capsys):
    get.side_effect = [page(1, "next"), page(2, title="Security Engineer")]
    with patch("src.cli.init_tables", side_effect=AssertionError), patch(
        "src.compass.get_con", side_effect=AssertionError
    ):
        assert main(["compass", "--sample", "--area", "security"]) == 0
    output = capsys.readouterr().out
    assert "2 US sample jobs" in output
    assert "Security Engineer" in output and output.count("Acme") == 1
    assert [c.kwargs["params"] for c in get.call_args_list] == [
        {"limit": 100}, {"limit": 100, "cursor": "next"}
    ]


@pytest.mark.parametrize("second", [page(1, "next"), page(2, stamp="tomorrow")])
def test_partial_samples_are_not_ranked(second):
    with patch("src.sources.sample.requests.get", side_effect=[page(1, "next"), second]):
        with pytest.raises(ValueError):
            sample_jobs()


def test_failed_request_is_not_an_empty_result(capsys):
    import requests

    with patch("src.sources.sample.requests.get", side_effect=requests.Timeout):
        assert main(["compass", "--sample", "--area", "security"]) == 1
    assert "Could not read" in capsys.readouterr().out


def test_terminal_controls_are_removed(capsys):
    job = {"organization": "Acme\x1b", "title": "Security\x9b Engineer", "url": "https://example.org\x07",
           "locations": [{"label": "Boston\x1b"}], "description_text": "Experience in security\x1b required"}
    with patch("src.cli.sample_jobs", return_value=[job]):
        assert main(["compass", "--sample", "--area", "security"]) == 0
    output = capsys.readouterr().out
    assert "Acme" in output and not any(c in output for c in "\x1b\x9b\x07")


@pytest.mark.parametrize("size, calls", [(501, 1), (6, 5)])
def test_size_and_request_limits(size, calls):
    pages = [page(i, str(i)) for i in range(6)]
    for response in pages:
        response.json.return_value["sample"]["size"] = size
    with patch("src.sources.sample.requests.get", side_effect=pages) as get:
        with pytest.raises(ValueError):
            sample_jobs()
    assert get.call_count == calls
