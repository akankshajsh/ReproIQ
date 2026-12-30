import os

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.rate_limiters import InMemoryRateLimiter

load_dotenv(override=True)

# Each hypothesis uses one planning call. Verification uses only the sandbox.
MAX_MODEL_CALLS = 7
INVESTIGATION_CALL_LIMIT = 4
MAX_EXPERIMENTS = min(3, MAX_MODEL_CALLS - INVESTIGATION_CALL_LIMIT)

model_options = {"model": "gpt-4o", "max_retries": 0, "timeout": 45}
if os.getenv("OPENROUTER_API_KEY") and not os.getenv("OPENAI_API_KEY"):
    model_options.update(
        model="openai/gpt-4o",
        rate_limiter=InMemoryRateLimiter(requests_per_second=0.30),
        model_provider="openai",
        base_url="https://openrouter.ai/api/v1",
        api_key=os.environ["OPENROUTER_API_KEY"],
    )
llm = init_chat_model(**model_options, temperature=0, configurable_fields=("temperature",))
