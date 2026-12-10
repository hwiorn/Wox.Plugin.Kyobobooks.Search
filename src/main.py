import platform
import re
import subprocess
import urllib.parse
import webbrowser

import httpx

from wox_plugin import (
    ActionContext,
    Context,
    LogLevel,
    Plugin,
    PluginInitParams,
    PublicAPI,
    Query,
    Result,
    ResultAction,
    WoxImage,
    WoxImageType,
    WoxPreview,
    WoxPreviewType,
)

# Kyobobooks API endpoint
KYOBOBOOKS_API_URL = "https://search.kyobobook.co.kr/srp/api/v1/search/autocomplete/shop"


class KyobobooksSearchPlugin(Plugin):
    api: PublicAPI
    http_client: httpx.AsyncClient

    async def init(self, ctx: Context, init_params: PluginInitParams) -> None:
        self.api = init_params.api
        self.http_client = httpx.AsyncClient(timeout=10.0)

    async def open_url_action(self, ctx: Context, action_context: ActionContext) -> None:
        """Open the book URL in browser"""
        url = action_context.context_data.get("url", "")
        if url:
            webbrowser.open(url)

    async def copy_url_action(self, ctx: Context, action_context: ActionContext) -> None:
        """Copy the book URL to clipboard"""
        url = action_context.context_data.get("url", "")
        if not url:
            return
        system = platform.system()

        try:
            if system == "Darwin":  # macOS
                subprocess.run(["pbcopy"], input=url.encode(), check=True)
            elif system == "Linux":
                # Try xclip first, then xsel
                try:
                    subprocess.run(["xclip", "-selection", "clipboard"], input=url.encode(), check=True)
                except FileNotFoundError:
                    subprocess.run(["xsel", "--clipboard", "--input"], input=url.encode(), check=True)
            elif system == "Windows":
                subprocess.run(["clip"], input=url.encode(), check=True)

            await self.api.notify(ctx, "URL이 클립보드에 복사되었습니다")
        except Exception as e:
            await self.api.log(ctx, LogLevel.ERROR, f"Failed to copy URL: {str(e)}")

    def _extract_search_term(self, query: Query) -> str:
        """Extract search term for both dedicated triggers and shared 'book ' global prefix."""
        raw_search = query.search.strip() if query.search else ""
        if not raw_search:
            return ""

        if query.is_global_query():
            parts = raw_search.split(maxsplit=1)
            if len(parts) == 2 and parts[0].lower() == "book":
                return parts[1].strip()
            return ""

        return raw_search

    async def query(self, ctx: Context, query: Query) -> list[Result]:
        results: list[Result] = []
        search_term = self._extract_search_term(query)

        # Return empty results if search term is empty
        if not search_term:
            return results

        try:
            # Make API request to Kyobobooks
            params = {"keyword": search_term.replace(" ", "+")}
            response = await self.http_client.get(KYOBOBOOKS_API_URL, params=params)
            response.raise_for_status()

            # Parse JSON response
            data = response.json()
            result_documents = data.get("data", {}).get("resultDocuments", [])

            # Convert each result to Wox Result
            for item in result_documents:
                prod_id = item.get("SALE_CMDTID", "")
                prod_type_code = item.get("SALE_CMDT_DVSN_CODE_SUB", "")

                # Map product type code to Korean label
                prod_type_map = {
                    "KOR": "[국내도서] ",
                    "ENG": "[서양도서] ",
                    "FUD": "[바로펀딩] ",
                    "GFT": "[기프트] ",
                    "EBK": "[EBOOK] ",
                }
                prod_type = prod_type_map.get(prod_type_code, "")

                # Parse fields from TOT_RELATE_HTML_LIST
                fields = item.get("TOT_RELATE_HTML_LIST", "").split("$@")

                # Extract fields based on API response structure
                prod_category = ""
                author = ""
                publisher = ""
                image_url = ""
                snippet = ""

                if len(fields) > 1:
                    prod_category = urllib.parse.unquote(fields[1])
                if len(fields) > 3:
                    author = urllib.parse.unquote(fields[3])
                if len(fields) > 4:
                    publisher = urllib.parse.unquote(fields[4])
                if len(fields) > 14:
                    image_url = urllib.parse.unquote(fields[14])
                if len(fields) > 21:
                    # Decode snippet and replace newlines with spaces
                    snippet = urllib.parse.unquote(fields[21])
                    # Replace all newlines and carriage returns with spaces
                    snippet = snippet.replace("\n", " ").replace("\r", " ")
                    # Replace multiple consecutive spaces with a single space
                    snippet = re.sub(r"\s+", " ", snippet).strip()

                # Get book title
                book_title = urllib.parse.unquote(item.get("CMDT_NAME", ""))

                # Construct title with author and category info
                author_info = f" - {author}" if author else ""
                category_info = f" ({prod_category})" if prod_category else ""
                title = f"{prod_type}{book_title}{author_info}{category_info}"

                # Construct subtitle with publisher and snippet
                pub_info = f"[{publisher}]" if publisher else ""
                sub_title_parts = [pub_info, snippet] if pub_info else [snippet]
                sub_title = " ".join(filter(None, sub_title_parts)) or "교보문고 도서 검색 결과"

                # Construct URL
                url = f"https://product.kyobobook.co.kr/detail/{prod_id}"

                # Build actions
                action_context_data = {"url": url}
                actions = [
                    ResultAction(
                        name="Open URL",
                        action=self.open_url_action,
                        is_default=True,
                        context_data=action_context_data,
                    ),
                    ResultAction(
                        name="Copy URL",
                        action=self.copy_url_action,
                        context_data=action_context_data,
                    ),
                ]

                # Create Wox Result with or without preview
                if image_url and image_url.startswith("http"):
                    results.append(
                        Result(
                            title=title,
                            sub_title=sub_title,
                            icon=WoxImage(
                                image_type=WoxImageType.RELATIVE,
                                image_data="image/app.png",
                            ),
                            preview=WoxPreview(
                                preview_type=WoxPreviewType.IMAGE,
                                preview_data=image_url,
                            ),
                            actions=actions,
                        )
                    )
                else:
                    results.append(
                        Result(
                            title=title,
                            sub_title=sub_title,
                            icon=WoxImage(
                                image_type=WoxImageType.RELATIVE,
                                image_data="image/app.png",
                            ),
                            actions=actions,
                        )
                    )

        except httpx.TimeoutException:
            results.append(
                Result(
                    title="검색 시간 초과",
                    sub_title="교보문고 API 응답 시간이 초과되었습니다. 다시 시도해주세요.",
                    icon=WoxImage(
                        image_type=WoxImageType.RELATIVE,
                        image_data="image/app.png",
                    ),
                )
            )
        except httpx.HTTPError as e:
            results.append(
                Result(
                    title="검색 오류",
                    sub_title=f"교보문고 API 호출 중 오류가 발생했습니다: {str(e)}",
                    icon=WoxImage(
                        image_type=WoxImageType.RELATIVE,
                        image_data="image/app.png",
                    ),
                )
            )
        except Exception as e:
            results.append(
                Result(
                    title="알 수 없는 오류",
                    sub_title=f"오류가 발생했습니다: {str(e)}",
                    icon=WoxImage(
                        image_type=WoxImageType.RELATIVE,
                        image_data="image/app.png",
                    ),
                )
            )

        return results


plugin = KyobobooksSearchPlugin()
