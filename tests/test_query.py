import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from wox_plugin import ActionContext, Context, PluginInitParams, Query

from src.main import KyobobooksSearchPlugin


class TestKyobobooksSearchPlugin(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.plugin = KyobobooksSearchPlugin()
        self.api = MagicMock()
        self.api.notify = AsyncMock()
        self.api.log = AsyncMock()
        await self.plugin.init(Context.new(), PluginInitParams(api=self.api, plugin_directory="/tmp"))

    def _make_fake_response(self) -> MagicMock:
        fields = [""] * 22
        fields[1] = "컴퓨터"
        fields[3] = "김상형"
        fields[4] = "한빛미디어"
        fields[14] = "https://contents.kyobobook.co.kr/sih/fit-in/200x0/pdt/9791162240540.jpg"
        fields[21] = "파이썬 입문서"

        fake_response = MagicMock()
        fake_response.raise_for_status = MagicMock()
        fake_response.json.return_value = {
            "data": {
                "resultDocuments": [
                    {
                        "SALE_CMDTID": "S000001234567",
                        "SALE_CMDT_DVSN_CODE_SUB": "KOR",
                        "CMDT_NAME": "파이썬 정복",
                        "TOT_RELATE_HTML_LIST": "$@".join(fields),
                    }
                ]
            }
        }
        return fake_response

    async def test_query_returns_wox_0_0_97_compatible_results(self) -> None:
        self.plugin.http_client.get = AsyncMock(return_value=self._make_fake_response())

        query = MagicMock(spec=Query)
        query.search = "파이썬"
        query.is_global_query.return_value = False

        results = await self.plugin.query(Context.new(), query)

        self.assertEqual(len(results), 1)
        result = results[0]
        self.assertIn("파이썬 정복", result.title)
        expected_url = "https://product.kyobobook.co.kr/detail/S000001234567"
        self.assertEqual(result.actions[0].context_data, {"url": expected_url})
        self.assertEqual(result.actions[1].context_data, {"url": expected_url})

        ctx = Context.new()
        action_ctx = ActionContext(result_id="", result_action_id="", context_data=result.actions[0].context_data)
        with patch("src.main.webbrowser.open") as mock_open:
            await self.plugin.open_url_action(ctx, action_ctx)
            mock_open.assert_called_once_with(expected_url)

    async def test_global_query_handles_shared_book_prefix_only(self) -> None:
        mock_get = AsyncMock(return_value=self._make_fake_response())
        self.plugin.http_client.get = mock_get

        unrelated = MagicMock(spec=Query)
        unrelated.search = "파이썬"
        unrelated.is_global_query.return_value = True
        self.assertEqual(await self.plugin.query(Context.new(), unrelated), [])
        mock_get.assert_not_awaited()

        shared = MagicMock(spec=Query)
        shared.search = "book 파이썬"
        shared.is_global_query.return_value = True
        results = await self.plugin.query(Context.new(), shared)
        mock_get.assert_awaited_once()
        self.assertEqual(len(results), 1)
        self.assertIn("파이썬 정복", results[0].title)


if __name__ == "__main__":
    unittest.main()
