# FreelanceOps Agent

A time-boxed, backend-only "FreelanceOps Agent" built for the AWS "Agents for Humans" hackathon. It automates processing a freelancer's inbox, categorizing requests, drafting replies, logging billable work, and surfacing only ambiguous or high-touch emails (like payment disputes or vague scope) for human review.

## Architecture

* **LLM / Agent**: Uses Anthropic's Claude 3 Haiku (or fallback mock) wrapped in a simulated `Strands SDK` abstraction.
* **API**: FastAPI for the REST layer.
* **Storage**: Local JSON file (`data/state.json`) for persistence. No DynamoDB.
* **Integrations**: Email and Calendar are mocked via local JSON fixtures (`fixtures/mock_inbox.json` and `fixtures/mock_calendar.json`). No real OAuth is used.

### What is Mocked vs. Real?
1. **Mocked**: 
    - **Email / Calendar**: Real APIs (like Gmail) are bypassed in favor of `fixtures/` JSON data to guarantee predictable paths for the demo.
    - **Strands SDK**: Since the Strands SDK was either unprovided or inaccessible during the build, a standard Tool-Calling loop was implemented that acts as a facade, calling Anthropic directly but structuring it cleanly. If an Anthropic API key is absent, it falls back to a deterministic routing function to ensure the CLI harness never breaks during testing.
2. **Real**: 
    - **Agent Logic**: The tool schemas, prompts, state management, and classification branching are all fully implemented. When an API key is provided, the LLM makes the real routing decisions.
    - **REST API**: Fully functional endpoints for driving the cycle and resolving escalations.

## Running Locally (CLI Harness)

The fastest way to see the agent work end-to-end is via the CLI harness. It requires no credentials.

```bash
# Setup
python -m venv venv
source venv/bin/activate  # or venv\Scripts\activate on Windows
pip install -r requirements.txt

# Copy env
cp .env.example .env

# Run the cycle
python cli_harness.py
```
*Note: Every time you run it, it marks the emails in `mock_inbox.json` as `processed: true`. You must set them back to `false` if you want to rerun the demo.*

## Running the API

```bash
uvicorn app.main:app --reload
```
Open `http://localhost:8000/docs` to see the Swagger UI.
You can POST to `/cycles/run` to trigger the agent loop.

## Testing
Run tests via pytest:
```bash
pytest tests/
```
