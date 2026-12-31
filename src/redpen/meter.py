import threading

from langchain_core.callbacks import BaseCallbackHandler


class Meter(BaseCallbackHandler):
    """Counts tokens of every model call it is passed to, even calls in a run that later fails.

    LangChain's UsageMetadataCallbackHandler skips models that report no model_name,
    which would silently switch the spending cap off for those providers.
    """

    def __init__(self):
        self.input_tokens = 0
        self.output_tokens = 0
        self._lock = threading.Lock()

    def on_llm_end(self, response, **kwargs) -> None:
        for generations in response.generations:
            for g in generations:
                usage = getattr(getattr(g, "message", None), "usage_metadata", None) or {}
                with self._lock:
                    self.input_tokens += usage.get("input_tokens", 0)
                    self.output_tokens += usage.get("output_tokens", 0)
