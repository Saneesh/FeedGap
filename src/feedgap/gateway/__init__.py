"""The model gateway: the one point every model call goes through.

It retries failed calls, keeps every run in the process within the provider's rate limits, caches
replies, prices each call, stops a run at its budget, and labels each call with its run's context.
"""
