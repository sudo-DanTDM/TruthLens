class AnalysisError(Exception):
    """The input could not be analysed. The message is shown to the user."""


class Unavailable(Exception):
    """A model or outside service is not available. Never replaced with a made-up result."""
