import asyncio
import base64
import json
import os
from functools import lru_cache

from openai import AsyncOpenAI

from . import settings as cfg


@lru_cache
def openai_client(provider):
    if provider == "azure_openai":
        endpoint = cfg.required("AZURE_OPENAI_ENDPOINT").rstrip("/")
        if not endpoint.endswith("/openai/v1"):
            endpoint += "/openai/v1"
        return AsyncOpenAI(
            base_url=endpoint + "/", api_key=cfg.required("AZURE_OPENAI_API_KEY"), timeout=40, max_retries=0
        )
    if provider != "openai":
        raise ValueError("Choose openai, azure_openai, or bedrock.")
    if not cfg.openai_key():
        raise ValueError("Set API_KEY_OPENAI in backend/.env.")
    return AsyncOpenAI(api_key=cfg.openai_key(), timeout=40, max_retries=0)


@lru_cache
def aws(service):
    import boto3
    from botocore.config import Config

    return boto3.client(
        service,
        region_name=os.getenv("AWS_REGION") or os.getenv("AWS_DEFAULT_REGION"),
        config=Config(connect_timeout=5, read_timeout=45, retries={"max_attempts": 1}),
    )


def embedding_model():
    if cfg.EMBEDDINGS == "azure_openai":
        return cfg.required("AZURE_OPENAI_EMBEDDING_DEPLOYMENT")
    if cfg.EMBEDDINGS == "bedrock":
        return os.getenv("BEDROCK_EMBEDDING_MODEL", "amazon.titan-embed-text-v2:0")
    return os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")


async def embed(texts):
    model = embedding_model()
    if cfg.EMBEDDINGS == "bedrock":

        def invoke(text):
            res = aws("bedrock-runtime").invoke_model(
                modelId=model,
                contentType="application/json",
                accept="application/json",
                body=json.dumps({"inputText": text, "normalize": True}),
            )
            return json.loads(res["body"].read())["embedding"]

        return [await asyncio.to_thread(invoke, text) for text in texts]
    resp = await openai_client(cfg.EMBEDDINGS).embeddings.create(
        model=model, input=texts, encoding_format="float"
    )
    return [row.embedding for row in sorted(resp.data, key=lambda row: row.index)]


def effort_arg(effort):
    if not effort:
        return {}
    return {"reasoning_effort": {"Extra": "xhigh"}.get(effort, effort.lower())}


def content_for_bedrock(content):
    if isinstance(content, str):
        return [{"text": content or " "}]
    parts = []
    for item in content:
        if item["type"] == "text":
            parts.append({"text": item["text"]})
        elif item["type"] == "image_url":
            url = item["image_url"]["url"]
            header, payload = url.split(",", 1)
            parts.append(
                {
                    "image": {
                        "format": header.split("/")[1].split(";")[0],
                        "source": {"bytes": base64.b64decode(payload)},
                    }
                }
            )
    return parts


def bedrock_args(model, messages):
    system = [{"text": m["content"]} for m in messages if m["role"] == "system"]
    history = []
    for m in messages:
        if m["role"] == "system" or (not history and m["role"] == "assistant"):
            continue
        parts = content_for_bedrock(m["content"])
        if history and history[-1]["role"] == m["role"]:
            history[-1]["content"].extend(parts)
        else:
            history.append({"role": m["role"], "content": parts})
    return {"modelId": model, "messages": history, "system": system}


async def choose_tools(model, messages, schema):
    if cfg.LLM == "bedrock":
        args = bedrock_args(model, messages)
        tool = {
            "name": "prepare_turn",
            "description": "Choose the running tools and requested times.",
            "inputSchema": {"json": schema},
        }
        response = await asyncio.to_thread(
            aws("bedrock-runtime").converse,
            **args,
            toolConfig={"tools": [{"toolSpec": tool}], "toolChoice": {"auto": {}}},
            inferenceConfig={"maxTokens": 512},
        )
        for item in response["output"]["message"]["content"]:
            if "toolUse" in item:
                return item["toolUse"]["input"]
        raise ValueError("The configured model did not select a tool.")
    response = await openai_client(cfg.LLM).chat.completions.create(
        model=model,
        messages=messages,
        tools=[
            {
                "type": "function",
                "function": {
                    "name": "prepare_turn",
                    "description": "Select running tools.",
                    "parameters": schema,
                },
            }
        ],
        tool_choice={"type": "function", "function": {"name": "prepare_turn"}},
        max_completion_tokens=1200,
    )
    return json.loads(response.choices[0].message.tool_calls[0].function.arguments)


async def stream_text(model, effort, messages):
    if cfg.LLM == "bedrock":
        response = await asyncio.to_thread(
            aws("bedrock-runtime").converse_stream,
            **bedrock_args(model, messages),
            inferenceConfig={"maxTokens": 1500},
        )
        stream = response["stream"]
        iterator = iter(stream)
        try:
            while (evt := await asyncio.to_thread(next, iterator, None)) is not None:
                value = evt.get("contentBlockDelta", {}).get("delta", {}).get("text")
                if value:
                    yield value
        finally:
            stream.close()
        return
    stream = await openai_client(cfg.LLM).chat.completions.create(
        model=model, messages=messages, stream=True, max_completion_tokens=4000, **effort_arg(effort)
    )
    async with stream:
        async for part in stream:
            if part.choices and part.choices[0].delta.content:
                yield part.choices[0].delta.content


class Files:
    def __init__(self, provider=None):
        self.provider = provider or cfg.STORAGE
        if self.provider == "local":
            self.root = cfg.DATA / "files"
            self.root.mkdir(parents=True, exist_ok=True)
        elif self.provider == "azure_blob":
            from azure.storage.blob import BlobServiceClient

            service = BlobServiceClient.from_connection_string(
                cfg.required("AZURE_STORAGE_CONNECTION_STRING")
            )
            self.container = service.get_container_client(cfg.required("AZURE_STORAGE_CONTAINER"))
        elif self.provider == "s3":
            self.bucket = cfg.required("S3_BUCKET")
        else:
            raise ValueError("STORAGE_PROVIDER must be local, azure_blob, or s3.")

    def put(self, key, data):
        if self.provider == "local":
            (self.root / key).write_bytes(data)
        elif self.provider == "s3":
            aws("s3").put_object(Bucket=self.bucket, Key="runpilot/" + key, Body=data)
        else:
            self.container.upload_blob(name=key, data=data, overwrite=True)

    def get(self, key):
        if self.provider == "local":
            return (self.root / key).read_bytes()
        if self.provider == "s3":
            return aws("s3").get_object(Bucket=self.bucket, Key="runpilot/" + key)["Body"].read()
        return self.container.download_blob(key).readall()

    def delete(self, key):
        if self.provider == "local":
            (self.root / key).unlink(missing_ok=True)
        elif self.provider == "s3":
            aws("s3").delete_object(Bucket=self.bucket, Key="runpilot/" + key)
        else:
            self.container.delete_blob(key)


files = lru_cache(maxsize=1)(Files)
