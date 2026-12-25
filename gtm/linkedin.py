"""We never fetch LinkedIn. This only builds a Google search link you click yourself."""
from urllib.parse import quote_plus


def search_link(person: str, company: str) -> str:
    return "https://www.google.com/search?q=" + quote_plus(f'"{person}" {company} site:linkedin.com/in')


def snippet_link(title: str) -> str:
    """For a LinkedIn post we only saw as a search-result snippet: a Google search for its title
    (we never store a linkedin.com link we did not get from you)."""
    return "https://www.google.com/search?q=" + quote_plus(f'"{title[:120]}" site:linkedin.com')
