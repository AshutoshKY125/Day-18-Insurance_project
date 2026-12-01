"""The clause-extraction engine (ADR 0004): PDF -> text -> sentences -> rules -> findings.

Pure Python, no web framework, no database. Everything here can be tested with plain
strings and bytes.
"""

RULESET_VERSION = "2026.12.1"  # stored with every saved analysis, bump when rules change
