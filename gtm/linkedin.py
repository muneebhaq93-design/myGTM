"""We never fetch LinkedIn. This only builds a Google search link you click yourself."""
from urllib.parse import quote_plus


def search_link(person: str, company: str) -> str:
    return "https://www.google.com/search?q=" + quote_plus(f'"{person}" {company} site:linkedin.com/in')
