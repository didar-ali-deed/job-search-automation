"""Natural-language interpretation tests are local and require no model service."""
import asyncio

from app.services.query_interpreter import interpret_query


def test_rule_fallback_extracts_title_and_combined_filters(monkeypatch):
    monkeypatch.setattr("app.services.query_interpreter.LOCAL_LLM_URL", "")
    result = asyncio.run(interpret_query(
        "Find junior remote Python Developer in lahore at Acme with SQL, "
        "salary above 100k PKR, last 7 days, active"
    ))

    assert result["ai_used"] is False
    assert result["job_titles"] == ["Python Developer"]
    assert result["filters"]["location"].lower() == "lahore"
    assert result["filters"]["company"] == "Acme"
    assert result["filters"]["work_mode"] == "Remote"
    assert result["filters"]["experience_level"] == "Entry"
    assert result["filters"]["required_skills"] == ["sql"]
    assert result["filters"]["minimum_salary"] == 100000
    assert result["filters"]["salary_currency"] == "PKR"
    assert result["filters"]["active_only"] is True


def test_local_model_cannot_override_explicit_query_filter(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            return None

        @staticmethod
        def json():
            return {"response": '{"job_titles":["Data Analyst"],"filters":{"work_mode":"Onsite"}}'}

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            return FakeResponse()

    monkeypatch.setattr("app.services.query_interpreter.LOCAL_LLM_URL", "http://localhost:11434/api/generate")
    monkeypatch.setattr("app.services.query_interpreter.httpx.AsyncClient", FakeClient)
    result = asyncio.run(interpret_query("remote data analyst"))

    assert result["ai_used"] is True
    assert result["filters"]["work_mode"] == "Remote"
