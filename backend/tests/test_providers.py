import importlib.util
import io
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from app import providers, retrieval
from app import settings as cfg


class ChatContracts(unittest.IsolatedAsyncioTestCase):
    async def test_openai_and_azure(self):
        for provider in ["openai", "azure_openai"]:
            with self.subTest(provider=provider):
                client = MagicMock()
                client.embeddings.create = AsyncMock(
                    return_value=SimpleNamespace(
                        data=[
                            SimpleNamespace(index=1, embedding=[0.0, 1.0]),
                            SimpleNamespace(index=0, embedding=[1.0, 0.0]),
                        ]
                    )
                )
                select_result = SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            message=SimpleNamespace(
                                tool_calls=[
                                    SimpleNamespace(
                                        function=SimpleNamespace(arguments='{"intent":"route"}')
                                    )
                                ]
                            )
                        )
                    ]
                )
                chunks = MagicMock()
                chunks.__aiter__.return_value = [
                    SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content="ready"))])
                ]
                client.chat.completions.create = AsyncMock(side_effect=[select_result, chunks])
                with (
                    patch.object(cfg, "LLM", provider),
                    patch.object(cfg, "EMBEDDINGS", provider),
                    patch.dict(os.environ, {"AZURE_OPENAI_EMBEDDING_DEPLOYMENT": "local-test"}),
                    patch.object(providers, "openai_client", return_value=client),
                ):
                    self.assertEqual(await providers.embed(["a", "b"]), [[1.0, 0.0], [0.0, 1.0]])
                    self.assertEqual(await providers.choose_tools("test", [], {}), {"intent": "route"})
                    self.assertEqual([x async for x in providers.stream_text("test", "Low", [])], ["ready"])
                    self.assertEqual(
                        client.chat.completions.create.call_args.kwargs["reasoning_effort"], "low"
                    )

    async def test_bedrock_converse_and_embeddings(self):
        client = MagicMock()
        client.converse.return_value = {
            "output": {"message": {"content": [{"toolUse": {"input": {"intent": "route"}}}]}}
        }
        stream = MagicMock()
        stream.__iter__.return_value = iter([{"contentBlockDelta": {"delta": {"text": "ready"}}}])
        client.converse_stream.return_value = {"stream": stream}
        client.invoke_model.return_value = {"body": io.BytesIO(b'{"embedding":[1,0]}')}
        messages = [{"role": "system", "content": "Coach"}, {"role": "user", "content": "Plan my week."}]
        with (
            patch.object(cfg, "LLM", "bedrock"),
            patch.object(cfg, "EMBEDDINGS", "bedrock"),
            patch.object(providers, "aws", return_value=client),
        ):
            self.assertEqual(await providers.choose_tools("test", messages, {}), {"intent": "route"})
            self.assertEqual([x async for x in providers.stream_text("test", None, messages)], ["ready"])
            self.assertEqual(await providers.embed(["endurance"]), [[1, 0]])
            self.assertEqual(
                client.converse.call_args.kwargs["messages"][0]["content"], [{"text": "Plan my week."}]
            )
            self.assertEqual(
                json.loads(client.invoke_model.call_args.kwargs["body"])["inputText"], "endurance"
            )


class StorageContracts(unittest.TestCase):
    @unittest.skipUnless(
        importlib.util.find_spec("azure"), "Install requirements-cloud.txt for Azure SDK contracts"
    )
    def test_blob(self):
        class Container:
            def __init__(self):
                self.data = {}

            def upload_blob(self, name, data, overwrite):
                self.data[name] = data

            def download_blob(self, key):
                return SimpleNamespace(readall=lambda: self.data[key])

            def delete_blob(self, key):
                del self.data[key]

        with (
            patch("azure.storage.blob.BlobServiceClient.from_connection_string") as build,
            patch.dict(
                os.environ,
                {"AZURE_STORAGE_CONNECTION_STRING": "example", "AZURE_STORAGE_CONTAINER": "runpilot"},
            ),
        ):
            container = Container()
            build.return_value.get_container_client.return_value = container
            store = providers.Files("azure_blob")
            store.put("test", b"run")
            self.assertEqual(store.get("test"), b"run")
            store.delete("test")
            self.assertFalse(container.data)

    @unittest.skipUnless(
        importlib.util.find_spec("boto3"), "Install requirements-cloud.txt for AWS SDK contracts"
    )
    def test_s3_and_vector_sdk_shapes(self):
        import boto3
        from botocore.stub import Stubber

        session = boto3.Session(
            aws_access_key_id="fixture", aws_secret_access_key="fixture", region_name="us-east-1"
        )
        s3 = session.client("s3")
        vector = session.client("s3vectors")
        with (
            patch.object(providers, "aws", side_effect=lambda name: {"s3": s3, "s3vectors": vector}[name]),
            patch.dict(
                os.environ,
                {
                    "S3_BUCKET": "runpilot-test",
                    "S3_VECTOR_BUCKET": "runpilot-vectors",
                    "S3_VECTOR_INDEX": "science",
                },
            ),
        ):
            with Stubber(s3) as st:
                loc = {"Bucket": "runpilot-test", "Key": "runpilot/run"}
                st.add_response("put_object", {}, dict(**loc, Body=b"5km"))
                st.add_response("get_object", {"Body": io.BytesIO(b"5km")}, loc)
                st.add_response("delete_object", {}, loc)
                files = providers.Files("s3")
                files.put("run", b"5km")
                self.assertEqual(files.get("run"), b"5km")
                files.delete("run")
                st.assert_no_pending_responses()
            with Stubber(vector) as st:
                loc = {"vectorBucketName": "runpilot-vectors", "indexName": "science"}
                rec = {
                    "key": "edition-taper",
                    "data": {"float32": [1.0, 0.0]},
                    "metadata": {"passage": "taper", "edition": "edition"},
                }
                st.add_response("put_vectors", {}, dict(**loc, vectors=[rec]))
                st.add_response(
                    "query_vectors",
                    {
                        "vectors": [{"key": rec["key"], "metadata": rec["metadata"]}],
                        "distanceMetric": "cosine",
                    },
                    dict(
                        **loc,
                        topK=1,
                        queryVector=rec["data"],
                        filter={"edition": {"$eq": "edition"}},
                        returnMetadata=True,
                    ),
                )
                store = retrieval.S3Vectors("edition", 2)
                store.put(["taper"], [[1.0, 0.0]])
                self.assertEqual(store.find([1.0, 0.0], 1), ["taper"])
                st.assert_no_pending_responses()

    @unittest.skipUnless(
        importlib.util.find_spec("azure"), "Install requirements-cloud.txt for Azure SDK contracts"
    )
    def test_azure_search_schema_and_query(self):
        from azure.core.exceptions import ResourceNotFoundError

        with (
            patch("azure.search.documents.indexes.SearchIndexClient") as admin,
            patch("azure.search.documents.SearchClient") as client,
            patch.dict(
                os.environ,
                {
                    "AZURE_SEARCH_ENDPOINT": "https://example.search.windows.net",
                    "AZURE_SEARCH_KEY": "fixture",
                },
            ),
        ):
            admin.return_value.get_index.side_effect = ResourceNotFoundError("missing")
            client.return_value.upload_documents.return_value = [SimpleNamespace(succeeded=True)]
            client.return_value.search.return_value = [{"passage": "taper"}]
            store = retrieval.AzureSearch("edition", 2)
            store.put(["taper"], [[1.0, 0.0]])
            self.assertEqual(store.find([1.0, 0.0], 1), ["taper"])
            schema = admin.return_value.create_index.call_args.args[0]
            self.assertEqual(
                next(f for f in schema.fields if f.name == "embedding").vector_search_dimensions, 2
            )
            self.assertEqual(client.return_value.search.call_args.kwargs["filter"], "edition eq 'edition'")


class RoutingContract(unittest.IsolatedAsyncioTestCase):
    async def test_weather_and_air_requests_and_cache_are_scoped_to_city(self):
        import httpx

        from app import mcp_tools
        from app.cities import CITIES

        calls = []

        def respond(req):
            lat, lon = (float(req.url.params[k]) for k in ("latitude", "longitude"))
            is_air = req.url.host.startswith("air-quality")
            calls.append((lat, lon, is_air))
            values = (
                {"european_aqi": [14]}
                if is_air
                else {
                    "temperature_2m": [lat],
                    "precipitation": [0],
                    "wind_speed_10m": [5],
                }
            )
            return httpx.Response(200, json={"hourly": {"time": ["2026-07-07T07:00"], **values}})

        transport = httpx.MockTransport(respond)
        client_class = httpx.AsyncClient
        with (
            patch.object(mcp_tools, "_forecasts", {}),
            patch.object(
                mcp_tools.httpx,
                "AsyncClient",
                side_effect=lambda **kw: client_class(transport=transport, **kw),
            ),
        ):
            for key in ("valencia", "barcelona", "madrid", "valencia"):
                city = CITIES[key]
                result = await mcp_tools.city_forecast(key)
                self.assertEqual(result["city"], key)
                self.assertEqual(result["windows"][0]["temperature_c"], city.latitude)
                self.assertEqual(result["windows"][0]["aqi"], 14)
                self.assertIn(f"longitude={city.longitude}", result["air_url"])
        expected = [
            (place.latitude, place.longitude, air) for place in CITIES.values() for air in (True, False)
        ]
        self.assertCountEqual(calls, expected)

    async def test_pedestrian_path_preserves_provider_geometry(self):
        import httpx

        from app import mcp_tools

        calls = []

        def respond(req):
            calls.append(req)
            if "/search/" in req.url.path:
                lat = 41.388 if "Arc" in req.url.path else 41.395
                return httpx.Response(200, json={"results": [{"position": {"lat": lat, "lon": 2.179}}]})
            return httpx.Response(
                200,
                json={
                    "routes": [
                        {
                            "summary": {"lengthInMeters": 820},
                            "legs": [
                                {
                                    "points": [
                                        {"latitude": 41.388, "longitude": 2.179},
                                        {"latitude": 41.395, "longitude": 2.179},
                                    ]
                                }
                            ],
                        }
                    ]
                },
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        with (
            patch.dict(os.environ, {"TOMTOM_API_KEY": "fixture"}),
            patch.object(mcp_tools.httpx, "AsyncClient", return_value=client),
        ):
            route = await mcp_tools.pedestrian_route(
                "Arc de Triomf", "Passeig de Sant Joan", city="barcelona"
            )
        for req in calls[:-1]:
            self.assertEqual((req.url.params["lat"], req.url.params["lon"]), ("41.3874", "2.1686"))
        self.assertEqual(route["city_name"], "Barcelona")
        self.assertEqual(calls[-1].url.params["travelMode"], "pedestrian")
        self.assertEqual(route["coordinates"], [[2.179, 41.388], [2.179, 41.395]])
        self.assertEqual(route["distance_km"], 0.82)
        self.assertNotIn("fixture", json.dumps(route))
