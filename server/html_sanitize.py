"""One place that cleans rich-text HTML before it is stored (lesson content, Lab instructions)."""
import nh3

ALLOWED_TAGS = {"p", "br", "strong", "em", "u", "s", "sub", "sup", "h2", "h3", "ul", "ol", "li", "a"}
ALLOWED_ATTRIBUTES = {"a": {"href"}}
ALLOWED_SCHEMES = {"http", "https", "mailto"}
MAX_HTML_LENGTH = 100000


def sanitize_html(value: str) -> str:
    return nh3.clean(
        value,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        url_schemes=ALLOWED_SCHEMES,
        link_rel="noopener noreferrer",
    )
