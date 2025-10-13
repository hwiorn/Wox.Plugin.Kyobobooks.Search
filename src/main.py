import urllib.parse

import httpx

from wox_plugin import (
    Context,
    Plugin,
    PluginInitParams,
    PublicAPI,
    Query,
    Result,
    WoxImage,
    WoxImageType,
)

# Kyobobooks API endpoint
KYOBOBOOKS_API_URL = "https://search.kyobobook.co.kr/srp/api/v1/search/autocomplete/shop"


class KyobobooksSearchPlugin(Plugin):
    api: PublicAPI
    http_client: httpx.AsyncClient

    async def init(self, ctx: Context, init_params: PluginInitParams) -> None:
        self.api = init_params.api
        self.http_client = httpx.AsyncClient(timeout=10.0)

    async def query(self, ctx: Context, query: Query) -> list[Result]:
        results: list[Result] = []
        search_term = query.search.strip() if query.search else ""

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
                fields = item.get("TOT_RELATE_HTML_LIST", "").split("\\$@")
                if len(fields) > 21:
                    prod_category = urllib.parse.unquote(fields[1]) if len(fields) > 1 else ""
                    snippet = urllib.parse.unquote(fields[21])
                else:
                    prod_category = ""
                    snippet = ""

                # Get book title
                book_title = urllib.parse.unquote(item.get("CMDT_NAME", ""))

                # Construct title and URL
                title = f"{prod_type}{book_title} {prod_category}"
                url = f"https://product.kyobobook.co.kr/detail/{prod_id}"

                # Create Wox Result
                results.append(
                    Result(
                        title=title,
                        sub_title=snippet if snippet else "교보문고 도서 검색 결과",
                        icon=WoxImage(
                            image_type=WoxImageType.RELATIVE,
                            image_data="image/app.png",
                        ),
                        context_data=url,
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
