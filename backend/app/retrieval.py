import asyncio
import hashlib
import json
import os
import re
import sys
from functools import lru_cache

from . import providers
from . import settings as cfg


@lru_cache
def passages():
    result = {}
    for paper in cfg.asset("papers.json"):
        for idx, section in enumerate(paper["sections"]):
            key = f"{paper['id']}-{idx}"
            result[key] = {
                "id": key,
                "kind": "Research",
                "title": paper["title"],
                "url": paper["url"],
                "section": section["section"],
                "excerpt": section["text"],
                "context": paper.get("study_context", ""),
                "attribution": paper["attribution"] + " · " + paper["license"],
            }
    return result


def document(row):
    return " ".join(row[k] for k in ("title", "section", "excerpt", "context"))


def edition():
    value = json.dumps(passages(), sort_keys=True) + cfg.EMBEDDINGS + providers.embedding_model()
    if cfg.EMBEDDINGS == "azure_openai":
        value += os.getenv("AZURE_OPENAI_ENDPOINT", "")
    return hashlib.sha256(value.encode()).hexdigest()[:16]


class Chroma:
    def __init__(self, scope, dimensions):
        import chromadb
        from chromadb.config import Settings

        path = os.getenv("CHROMA_PATH") or str(cfg.DATA / "chroma")
        # Chroma's native Rust upsert can terminate the interpreter on Windows.
        # Its Python segment backend uses the same collection API and persists the index.
        settings = Settings(anonymized_telemetry=False)
        if sys.platform == "win32":
            settings.chroma_api_impl = "chromadb.api.segment.SegmentAPI"
        client = chromadb.PersistentClient(path=path, settings=settings)
        self.collection = client.get_or_create_collection(
            "runpilot-" + scope, embedding_function=None, metadata={"hnsw:space": "cosine"}
        )

    def put(self, ids, vectors):
        self.collection.upsert(ids=ids, embeddings=vectors)

    def find(self, vector, n):
        if not self.collection.count():
            return []
        return self.collection.query(query_embeddings=[vector], n_results=n, include=[])["ids"][0]


class AzureSearch:
    def __init__(self, scope, dimensions):
        from azure.core.credentials import AzureKeyCredential
        from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
        from azure.search.documents import SearchClient
        from azure.search.documents.indexes import SearchIndexClient
        from azure.search.documents.indexes.models import (
            HnswAlgorithmConfiguration,
            SearchField,
            SearchFieldDataType,
            SearchIndex,
            SimpleField,
            VectorSearch,
            VectorSearchProfile,
        )

        endpoint = cfg.required("AZURE_SEARCH_ENDPOINT")
        credential = AzureKeyCredential(cfg.required("AZURE_SEARCH_KEY"))
        name = os.getenv("AZURE_SEARCH_INDEX", "runpilot-science")
        admin = SearchIndexClient(endpoint, credential)
        try:
            admin.get_index(name)
        except ResourceNotFoundError:
            vector = SearchField(
                name="embedding",
                type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                searchable=True,
                vector_search_dimensions=dimensions,
                vector_search_profile_name="similarity",
            )
            fields = [
                SimpleField(name="id", type="Edm.String", key=True),
                SimpleField(name="edition", type="Edm.String", filterable=True),
                SimpleField(name="passage", type="Edm.String"),
                vector,
            ]
            config = VectorSearch(
                algorithms=[HnswAlgorithmConfiguration(name="hnsw")],
                profiles=[VectorSearchProfile(name="similarity", algorithm_configuration_name="hnsw")],
            )
            try:
                admin.create_index(SearchIndex(name=name, fields=fields, vector_search=config))
            except ResourceExistsError:
                admin.get_index(name)
        self.client = SearchClient(endpoint, name, credential)
        self.scope = scope

    def put(self, ids, vectors):
        results = self.client.upload_documents(
            [
                {"id": self.scope + "-" + key, "edition": self.scope, "passage": key, "embedding": vec}
                for key, vec in zip(ids, vectors, strict=True)
            ]
        )
        if not all(r.succeeded for r in results):
            raise RuntimeError("Azure AI Search could not index every passage.")

    def find(self, vector, n):
        from azure.search.documents.models import VectorizedQuery

        q = VectorizedQuery(vector=vector, k_nearest_neighbors=n, fields="embedding")
        return [
            r["passage"]
            for r in self.client.search(
                search_text=None,
                vector_queries=[q],
                filter=f"edition eq '{self.scope}'",
                select=["passage"],
                top=n,
            )
        ]


class S3Vectors:
    def __init__(self, scope, dimensions):
        self.scope = scope
        self.index = {
            "vectorBucketName": cfg.required("S3_VECTOR_BUCKET"),
            "indexName": cfg.required("S3_VECTOR_INDEX"),
        }
        self.client = providers.aws("s3vectors")

    def put(self, ids, vectors):
        self.client.put_vectors(
            **self.index,
            vectors=[
                {
                    "key": self.scope + "-" + key,
                    "data": {"float32": vec},
                    "metadata": {"edition": self.scope, "passage": key},
                }
                for key, vec in zip(ids, vectors, strict=True)
            ],
        )

    def find(self, vector, n):
        result = self.client.query_vectors(
            **self.index,
            topK=n,
            queryVector={"float32": vector},
            filter={"edition": {"$eq": self.scope}},
            returnMetadata=True,
        )
        return [r["metadata"]["passage"] for r in result["vectors"]]


@lru_cache(maxsize=4)
def vector_store(provider, scope, dimensions):
    types = {"chroma": Chroma, "azure_ai_search": AzureSearch, "s3_vectors": S3Vectors}
    if provider not in types:
        raise ValueError("Unknown VECTOR_DB_PROVIDER.")
    return types[provider](scope, dimensions)


async def reindex():
    docs = passages()
    vectors = await providers.embed([document(item) for item in docs.values()])
    store = await asyncio.to_thread(vector_store, cfg.VECTOR, edition(), len(vectors[0]))
    await asyncio.to_thread(store.put, list(docs), vectors)
    return len(docs)


async def indexed_results(store, vector, limit):
    # Azure can acknowledge a write before it is visible to search.
    for delay in [0, 0.5, 1, 2, 4] if cfg.VECTOR == "azure_ai_search" else [0]:
        if delay:
            await asyncio.sleep(delay)
        found = await asyncio.to_thread(store.find, vector, limit)
        if found:
            return found
    return []


async def search(text, limit=3):
    docs = passages()
    try:
        query = (await providers.embed([text]))[0]
        store = await asyncio.to_thread(vector_store, cfg.VECTOR, edition(), len(query))
        found = await asyncio.to_thread(store.find, query, limit)
        if not found:
            await reindex()
            found = await indexed_results(store, query, limit)
        matches = [docs[key] for key in found if key in docs]
        if matches:
            return matches, f"{cfg.VECTOR} vector search · {len(matches)} passages"
        raise ValueError("Index is empty.")
    except Exception as exc:
        words = set(re.findall(r"[a-z]{3,}", text.lower())) - {
            "the",
            "and",
            "for",
            "with",
            "can",
            "how",
            "what",
        }
        ranked = sorted(
            docs.values(), key=lambda row: sum(w in document(row).lower() for w in words), reverse=True
        )
        return ranked[:limit], f"Local text search · vector service unavailable ({type(exc).__name__})"
