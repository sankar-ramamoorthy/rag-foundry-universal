"""Spec 026 FR-019: a change to either version is a different screening.

``tests/screening/test_versions.py`` fails when the sources change without one.
"""

# The rules: what counts as a credential.
POLICY_VERSION = "1"
# The code applying them.
IMPLEMENTATION_VERSION = "1"
