import os

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain_core.rate_limiters import InMemoryRateLimiter

load_dotenv(override=True)

# Each round investigates, then experiments. If nothing reproduces, investigation reruns
# with the results. The first reproduced failure gets up to MAX_FIX_ATTEMPTS fix proposals.
MAX_ROUNDS = 2
INVESTIGATION_CALL_LIMIT = 4
EXPERIMENT_CALL_LIMIT = 5
MAX_FIX_ATTEMPTS = 2
MAX_MODEL_CALLS = MAX_ROUNDS * (INVESTIGATION_CALL_LIMIT + EXPERIMENT_CALL_LIMIT) + MAX_FIX_ATTEMPTS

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
