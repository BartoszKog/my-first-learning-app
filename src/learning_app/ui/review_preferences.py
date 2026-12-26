"""Process-wide daily SRS review preferences backed by SharedPreferences."""

from learning_app.ui.preferences import get_shared_preferences

DAILY_NEW_LIMIT_KEY = "review_daily_new_limit"
DAILY_REVIEW_LIMIT_KEY = "review_daily_review_limit"


class ReviewPreferences:
    """Runtime daily-review settings loaded at startup and edited from Settings.

    Attributes:
        daily_new_limit: Maximum unenrolled ``Known`` cards introduced into SRS
            reviews per local study day.
        daily_review_limit: Soft daily cap on total cards in a daily review
            queue. Users can continue past this cap with "Review more".
    """

    DAILY_NEW_LIMIT_MIN = 0
    DAILY_NEW_LIMIT_MAX = 50
    DAILY_NEW_LIMIT_DEFAULT = 15

    DAILY_REVIEW_LIMIT_MIN = 10
    DAILY_REVIEW_LIMIT_MAX = 200
    DAILY_REVIEW_LIMIT_DEFAULT = 50

    daily_new_limit: int = DAILY_NEW_LIMIT_DEFAULT
    daily_review_limit: int = DAILY_REVIEW_LIMIT_DEFAULT

    @classmethod
    def parse_daily_new_limit(cls, raw: object) -> int:
        """Parse stored daily new-card limit, clamping to the allowed range."""
        return cls._parse_limit(
            raw,
            default=cls.DAILY_NEW_LIMIT_DEFAULT,
            minimum=cls.DAILY_NEW_LIMIT_MIN,
            maximum=cls.DAILY_NEW_LIMIT_MAX,
        )

    @classmethod
    def parse_daily_review_limit(cls, raw: object) -> int:
        """Parse stored daily review limit, clamping to the allowed range."""
        return cls._parse_limit(
            raw,
            default=cls.DAILY_REVIEW_LIMIT_DEFAULT,
            minimum=cls.DAILY_REVIEW_LIMIT_MIN,
            maximum=cls.DAILY_REVIEW_LIMIT_MAX,
        )

    @classmethod
    def _parse_limit(
        cls,
        raw: object,
        *,
        default: int,
        minimum: int,
        maximum: int,
    ) -> int:
        if isinstance(raw, bool) or raw is None:
            return default
        if isinstance(raw, str):
            raw = raw.strip()
            if raw == "":
                return default
        try:
            value = int(raw)
        except (TypeError, ValueError):
            return default
        if value < minimum:
            return minimum
        if value > maximum:
            return maximum
        return value

    @classmethod
    async def load_from_preferences(cls) -> None:
        """Load review limits from ``SharedPreferences``, seeding defaults if missing."""
        storage = get_shared_preferences()
        if not await storage.contains_key(DAILY_NEW_LIMIT_KEY):
            await storage.set(DAILY_NEW_LIMIT_KEY, str(cls.DAILY_NEW_LIMIT_DEFAULT))
        cls.daily_new_limit = cls.parse_daily_new_limit(
            await storage.get(DAILY_NEW_LIMIT_KEY)
        )
        if not await storage.contains_key(DAILY_REVIEW_LIMIT_KEY):
            await storage.set(
                DAILY_REVIEW_LIMIT_KEY, str(cls.DAILY_REVIEW_LIMIT_DEFAULT)
            )
        cls.daily_review_limit = cls.parse_daily_review_limit(
            await storage.get(DAILY_REVIEW_LIMIT_KEY)
        )

    @classmethod
    async def save_daily_new_limit(cls, limit: int) -> None:
        """Persist and apply the daily new-card limit."""
        cls.daily_new_limit = cls.parse_daily_new_limit(limit)
        await get_shared_preferences().set(
            DAILY_NEW_LIMIT_KEY,
            str(cls.daily_new_limit),
        )

    @classmethod
    async def save_daily_review_limit(cls, limit: int) -> None:
        """Persist and apply the daily total review limit."""
        cls.daily_review_limit = cls.parse_daily_review_limit(limit)
        await get_shared_preferences().set(
            DAILY_REVIEW_LIMIT_KEY,
            str(cls.daily_review_limit),
        )
