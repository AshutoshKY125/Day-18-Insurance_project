"""Phase 11: the smart-search route is public, rate-limited as "ai" and has a long timeout."""

from app.config import get_settings
from app.routing import AuthMode, match_route


def test_search_route_is_public_with_ai_bucket():
    rule = match_route("/api/v1/search/policies")
    assert (rule.upstream, rule.auth, rule.rate_limit) == ("search", AuthMode.PUBLIC, "ai")


def test_search_has_its_own_upstream_and_timeout():
    settings = get_settings()
    assert "search" in settings.upstream_urls()
    assert settings.upstream_timeout("search") > settings.upstream_timeout("catalogue")
