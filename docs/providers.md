# Provider setup

RunPilot reads settings from the process environment and `backend/.env`. Process variables take precedence. Configure only the integrations you select. Keep the existing key in the backend. Restart the local server after changing settings.

| Setting | Default | Azure | AWS |
|---|---|---|---|
| `LLM_PROVIDER` | `openai` | `azure_openai` | `bedrock` |
| `EMBEDDING_PROVIDER` | `openai` | `azure_openai` | `bedrock` |
| `VECTOR_DB_PROVIDER` | `chroma` | `azure_ai_search` | `s3_vectors` |
| `STORAGE_PROVIDER` | `local` | `azure_blob` | `s3` |
| `DATABASE_URL` | SQLite under `backend/data` | PostgreSQL URL | PostgreSQL URL |

Install the extra SDKs once for a cloud profile. Run these commands from `backend`.

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-cloud.txt
~~~

## Local defaults

Set `API_KEY_OPENAI` or `OPENAI_API_KEY`. Chat defaults to `gpt-5.4-mini` and `gpt-5.4`. Override the two slots with `OPENAI_MODEL_FAST` and `OPENAI_MODEL`. An empty slot hides that model. Supported reasoning models expose effort choices. For another compatible deployment, set its corresponding `_EFFORTS` variable to a comma-separated subset of `Low,Medium,High,Extra`, where Extra requests `xhigh`.

`OPENAI_EMBEDDING_MODEL` defaults to `text-embedding-3-small`. `CHROMA_PATH` overrides the persistent index location. On Windows the app uses Chroma’s Python segment implementation with its persistent HNSW dependency. Linux and macOS use Chroma’s default engine.

## Azure

Select one or more Azure adapters. Their resources may be in different subscriptions or used alongside other providers.

~~~dotenv
LLM_PROVIDER=azure_openai
EMBEDDING_PROVIDER=azure_openai
AZURE_OPENAI_ENDPOINT=https://YOUR-RESOURCE.openai.azure.com
AZURE_OPENAI_API_KEY=<server key>
AZURE_OPENAI_CHAT_DEPLOYMENT=<chat deployment name>
AZURE_OPENAI_EMBEDDING_DEPLOYMENT=<embedding deployment name>
VECTOR_DB_PROVIDER=azure_ai_search
AZURE_SEARCH_ENDPOINT=https://YOUR-SERVICE.search.windows.net
AZURE_SEARCH_KEY=<search admin key>
AZURE_SEARCH_INDEX=runpilot-science
STORAGE_PROVIDER=azure_blob
AZURE_STORAGE_CONNECTION_STRING=<storage connection string>
AZURE_STORAGE_CONTAINER=runpilot
~~~

- Deploy a tool-capable chat model and a text embedding model. The adapter uses the Azure OpenAI v1 endpoint. `AZURE_OPENAI_FAST_DEPLOYMENT` optionally adds a second model choice. Configure effort controls for an Azure model only when its deployment supports them. [Azure OpenAI v1 API](https://learn.microsoft.com/en-us/azure/ai-foundry/openai/api-version-lifecycle)
- Create a vector-capable Azure AI Search service. RunPilot creates the named index on first use with the embedding dimension, a filterable corpus edition and a passage identifier. The configured key needs index creation, document write and query access. [Azure vector search](https://learn.microsoft.com/en-us/azure/search/vector-search-overview)
- Create the blob container first. The credential needs read, write and delete access for attachments. [Azure Blob Storage for Python](https://learn.microsoft.com/en-us/azure/storage/blobs/storage-quickstart-blobs-python)

## AWS

Use the standard AWS credential chain, such as a named local profile or an IAM role. Set `AWS_REGION` to a region offering the selected services. The ordinary object bucket and the vector bucket are separate AWS resources.

~~~dotenv
LLM_PROVIDER=bedrock
EMBEDDING_PROVIDER=bedrock
AWS_PROFILE=runpilot
AWS_REGION=us-east-1
BEDROCK_MODEL_ID=<tool-capable model or inference profile ID>
BEDROCK_EMBEDDING_MODEL=amazon.titan-embed-text-v2:0
VECTOR_DB_PROVIDER=s3_vectors
S3_VECTOR_BUCKET=<your vector bucket>
S3_VECTOR_INDEX=runpilot-science
STORAGE_PROVIDER=s3
S3_BUCKET=<your ordinary object bucket>
~~~

- Give the role Bedrock model invocation and streaming invocation access. Choose a chat model that supports client-side tool use with Converse and text streaming with ConverseStream. `BEDROCK_FAST_MODEL_ID` optionally adds a second slot. The embedding adapter implements the Amazon Titan Text Embeddings V2 request format. [Bedrock tool use](https://docs.aws.amazon.com/bedrock/latest/userguide/tool-use.html) · [Titan embeddings](https://docs.aws.amazon.com/bedrock/latest/userguide/titan-embedding-models.html)
- Create a vector bucket and a cosine, float32 index matching your embedding model. Titan V2 defaults to 1024 dimensions and OpenAI `text-embedding-3-small` to 1536. Keep the metadata field `edition` filterable. Grant `s3vectors:PutVectors`, `s3vectors:QueryVectors` and `s3vectors:GetVectors` on the index for queries that return passage metadata. [S3 Vectors](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-vectors.html) · [Query permissions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/s3-vectors-query.html)
- Create the ordinary bucket and allow `s3:PutObject`, `s3:GetObject` and `s3:DeleteObject` on its `runpilot/*` prefix.

## Switch and verify

To keep OpenAI for chat while moving search to AWS, change only `VECTOR_DB_PROVIDER`, `S3_VECTOR_BUCKET`, `S3_VECTOR_INDEX` and the AWS region/credentials. Rebuild the research index and exercise its retrieval path.

~~~powershell
.\.venv\Scripts\python.exe -m app.cli reindex
.\.venv\Scripts\python.exe -m app.cli verify retrieval
.\.venv\Scripts\python.exe -m app.cli verify chat
.\.venv\Scripts\python.exe -m app.cli verify storage
~~~

Changing the embedding provider or model selects a separate corpus edition. When the embedding dimension changes, choose a new compatible cloud index before reindexing. Reindexing always starts from the bundled source passages, so citations continue to identify the original text. Storage verification writes, reads and removes one uniquely named test object.

To retain existing attachments, configure credentials for both stores, keep `STORAGE_PROVIDER` pointed at the source, then copy and verify the bytes before selecting the destination.

~~~powershell
.\.venv\Scripts\python.exe -m app.cli copy-files --to s3
~~~

The destination may be `s3`, `azure_blob` or `local`. Attachments keep their existing IDs. Copies are safe to retry.

For PostgreSQL, supply `DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/runpilot?sslmode=require`. The app creates its tables in the selected database and seeds an empty database. Existing chats and calendar history belong to the database that created them. Back up or migrate those tables before selecting a different database if you want to carry that history across.
