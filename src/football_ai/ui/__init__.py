"""Streamlit front end.

The UI talks to the API over HTTP and never opens a database connection of
its own. One path to the data means one place where the privilege boundary,
the sample warnings and the error mapping are enforced; two paths means the
second one silently falls behind - and the one that falls behind is always
the one nothing measures.
"""
