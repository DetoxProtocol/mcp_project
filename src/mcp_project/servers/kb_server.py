from pydantic import BaseModel, Field
from mcp.server import MCPServer
from importlib.resources import files
from mcp.server.mcpserver.exceptions import ResourceNotFoundError
from typing import Annotated
import re

# creating a new instance of the MCPServer class

kb_server = MCPServer(
    name="kb_server",
    title="Knowledge Base Server",
    description="A server that provides access to a knowledge base.",
)


class Article(BaseModel):
    """
    A class representing an article in the knowledge base.
    """

    slug: str = Field(description="A unique identifier for the article.")
    title: str = Field(description="The title of the article.")
    text: str = Field(description="The content of the article.")


class SearchHit(BaseModel):
    """
    Class which holds result of searched articles
    """

    slug: str = Field(description="A unique identifier for the article.")
    title: str = Field(description="The title of the article.")
    uri: str = Field(description="Resource address of the full article.")
    text: str = Field(description="The content of the article.")


def load_articles() -> dict[str, Article]:
    """
    Load articles from a data source and return them as a dictionary.

    Returns:
        dict[str, Article]: A dictionary of articles with slugs as keys.
    """

    articles: dict[str, Article] = {}

    for file in files("mcp_project.data.articles").iterdir():
        if file.name.endswith(".md"):
            slug = file.name.removesuffix(".md")
            text = file.read_text(encoding="utf-8")
            title = text.splitlines()[0].removeprefix("# ")
            articles[slug] = Article(slug=slug, title=title, text=text)
    return dict(sorted(articles.items()))


def words(text: str) -> set[str]:
    """
    Extract the common words from the given text
    lowercase conversion and include whcih len is more than 2
    """
    return {word for word in re.findall(r"[a-z0-9]+", text.lower()) if len(word) > 2}


COMMON_WORDS = words(
    "the and for not are how does can you your with this that when what use work"
)


def search(articles: dict[str, Article], query: str, limit: int) -> list[Article]:
    """
    Search for articles that match the given query.

    Args:
        articls (dict[str, Article]): A dictionary of articles to search.
        query (str): The search query.
        limit (int): The maximum number of articles to return.

    Returns:
        list[Article]: A list of articles that match the query.
    """
    wanted = words(query) - COMMON_WORDS

    def score(article: Article) -> int:
        in_title = len(wanted & words(article.title + " " + article.slug))
        return 3 * in_title + len(wanted & words(article.text))

    ranked = sorted(articles.values(), key=score, reverse=True)
    return [article for article in ranked[:limit] if score(article) > 0]


def build_server() -> MCPServer:
    mcp = MCPServer()

    articles = load_articles()

    @mcp.tool(
        title="Search help articles",
        annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False),
    )
    def search_articles(
        query: Annotated[
            str,
            Field(
                min_length=2,
                max_length=200,
                description="Words that describe the problem.",
            ),
        ],
        limit: Annotated[
            int, Field(ge=1, le=5, description="Most results to return.")
        ] = 2,
    ) -> list[SearchHit]:
        """Search the company help articles about IT problems. Returns the best matches."""
        return [
            SearchHit(
                slug=a.slug, title=a.title, uri=f"kb://articles/{a.slug}", text=a.text
            )
            for a in search(articles, query, limit)
        ]

    @mcp.resource(
        "kb://articles", title="All help articles", mime_type="application/json"
    )
    def article_list() -> list[dict[str, str]]:
        """The name and title of every article."""
        return [{"slug": a.slug, "title": a.title} for a in articles.values()]

    @mcp.resource(
        "kb://articles/{slug}", title="One help article", mime_type="text/markdown"
    )
    def article(slug: str) -> str:
        """The full text of one article."""
        # The slug is a key in a dict, never a file path. So "../../etc/passwd" finds nothing.
        if slug not in articles:
            raise ResourceNotFoundError(f"No article named {slug!r}.")
        return articles[slug].text

    