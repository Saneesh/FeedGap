class ConfigError(Exception):
    """Raised when FeedGap's configuration cannot work. Carries every problem found."""

    def __init__(self, *problems: str) -> None:
        super().__init__("\n".join(problems))
        self.problems: tuple[str, ...] = problems
