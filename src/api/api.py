"""Local incident intake for the ReproIQ web form."""

import json
from wsgiref.simple_server import make_server

from langchain.agents.middleware.model_call_limit import ModelCallLimitExceededError
from openai import RateLimitError
from src.graph import app as reproiq_graph
from src.agents.privacy import redact


def reproAndFix(incident_summary: str, repository: str = "ShopLab") -> dict:
    """Return the experiment output from the completed graph."""
    result = reproiq_graph.invoke({
        "incident_summary": redact(incident_summary),
        "repository": repository
    })

    return {"experiment_results": result.get("experiment_results", [])}


def app(environ, start_response):
    def respond(status, data):
        start_response(status, [("Content-Type", "application/json")])
        return [json.dumps(data).encode("utf-8")]

    try:
        return handle_request(environ, respond)
    except RateLimitError:
        return respond("429 Too Many Requests", {
            "error": "The AI service reached its request limit. Please try again in a minute."
        })
    except ModelCallLimitExceededError:
        return respond("422 Unprocessable Entity", {
            "error": "Investigation reached its step limit. Try adding the order ID or approximate time."
        })


def handle_request(environ, respond):
    if environ["PATH_INFO"] != "/api/incidents":
        return respond("404 Not Found", {"error": "Unknown endpoint"})
    if environ["REQUEST_METHOD"] != "POST":
        return respond("405 Method Not Allowed", {"error": "Use POST"})

    try:
        size = int(environ.get("CONTENT_LENGTH") or 0)
        if not 0 < size <= 1_000_000:
            return respond("400 Bad Request", {"error": "Invalid request size"})
        report = json.loads(environ["wsgi.input"].read(size))
    except ValueError:
        return respond("400 Bad Request", {"error": "Invalid JSON"})

    if not isinstance(report, dict):
        return respond("400 Bad Request", {"error": "Expected a JSON object"})

    summary = report.get("description")
    if not isinstance(summary, str) or not summary.strip():
        return respond("400 Bad Request", {"error": "Enter an incident description"})

    repository = report.get("repository", "ShopLab")
    if len(summary) > 8000:
        return respond("400 Bad Request", {"error": "Limit the description to 8,000 characters."})
    if repository != "ShopLab":
        return respond("422 Unprocessable Entity", {"error": "Experiments currently support only ShopLab."})

    return respond("200 OK", reproAndFix(summary.strip(), repository))


if __name__ == "__main__":
    with make_server("127.0.0.1", 8000, app) as server:
        print("Listening at http://127.0.0.1:8000/api/incidents")
        server.serve_forever()
