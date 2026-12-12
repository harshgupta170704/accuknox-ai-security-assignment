# Assignment 2

## Q1. Self rating

A = can code independently, B = can code under supervision, C = little or no understanding.

| Area | Rating | What I've built that backs it up |
|---|:-:|---|
| LLM | **A** | [YouTube AI Assistant](https://github.com/harshgupta170704/youtube-ai-assistant): a Chrome extension that does RAG over a video's transcript, with Gemini, DeepSeek and Groq as fallbacks. [MCP Gateway](https://github.com/harshgupta170704/MCP-Gateway-on-Kubernetes): a tool-calling chat agent behind per-role tool permissions and an audit log. |
| Deep Learning | **A** | [3D-Tumor-Infiltration-Solver](https://github.com/harshgupta170704/3D-Tumor-Infiltration-Solver): MONAI 3D ResNet trained with a physics (PDE) loss. [medvoice-asr](https://github.com/harshgupta170704/medvoice-asr): fine-tuned Whisper plus BioBERT NER, exported to ONNX INT8. |
| AI (broader: agents, CV, applied systems) | **A** | [zero-harm-intelligence](https://github.com/harshgupta170704/zero-harm-intelligence) (sensor rules plus a PyTorch model, hash-chained audit log), real-time hand gesture to sentence with MediaPipe, CV and robotics internship at Garuda Aerospace. |
| ML | **A** | [Luffy Music Player](https://github.com/harshgupta170704/Luffy-Music-Player): KNN on 14 audio features for content-based recommendations, plus SVD collaborative filtering. [Research-Paper-Search-Engine](https://github.com/harshgupta170704/Research-Paper-Search-Engine): semantic search over documents with embeddings in a vector database. Data Engineer intern at Visage (Bombay Shaving Company). |

Where I'm honest with myself: I can build and debug these on my own, but I haven't trained a large model from scratch or run LLM serving at real production scale. On the security side of AI, I've built controls (tool RBAC, SSRF guard, prompt injection handling in the gateway) more than I've done red-teaming, and red-teaming is the part I want to get much better at in this role.

---

## Q2. Key architectural components of an LLM-based chatbot

A chatbot is maybe 10% "call the model" and 90% everything around it: what context you give it, what it is allowed to do, and how you know it's giving right answers. I think of it as two pipelines (one offline, one per request) plus three things that wrap the request path: guardrails, tools, and observability.

### The big picture

```mermaid
flowchart TB
    subgraph Offline["Offline: knowledge ingestion"]
        S[Docs, wikis, tickets, PDFs] --> L[Load and clean]
        L --> C[Chunk with metadata]
        C --> E1[Embedding model]
        E1 --> V[(Vector DB)]
        C --> K[(Keyword index)]
    end

    subgraph Online["Online: one chat turn"]
        U[User] --> GW[API gateway: auth, rate limit]
        GW --> IG[Input guardrails]
        IG --> O[Orchestrator]
        O <--> M[(Conversation memory)]
        O --> R[Retriever: hybrid search, ACL filter, rerank]
        R --> V
        R --> K
        O --> P[Prompt builder]
        P --> LLM[LLM router and fallback]
        LLM <--> T[Tools with least privilege]
        LLM --> OG[Output guardrails]
        OG --> U
    end

    O -.-> OBS[Tracing, cost, evals, feedback]
    LLM -.-> OBS
```

### The components

| # | Component | What it does | Decisions that matter |
|---|---|---|---|
| 1 | **Client and API gateway** | Chat UI (web, Slack, extension), streaming responses, auth, per-user rate limits | Stream tokens (SSE or WebSocket) so the first words arrive in under a second. Authenticate before anything touches the model, because every call costs money. |
| 2 | **Ingestion pipeline** | Turns source documents into searchable chunks | Chunk by structure (headings, sections), not fixed characters. Keep metadata on every chunk: source, date, **who is allowed to see it**. Re-index on change, not on a timer. |
| 3 | **Embedding model** | Turns text into vectors | Must be the same model at ingestion and query time. Changing it means re-embedding everything. |
| 4 | **Vector DB plus keyword index** | Finds relevant chunks | Hybrid search: vectors catch meaning ("can't log in" matches "authentication failure"), keywords catch exact terms (error codes, CVE IDs, function names) that embeddings blur. More in Q3. |
| 5 | **Retriever and reranker** | Picks the best 3 to 8 chunks out of the top 50 | A cross-encoder reranker is the cheapest big quality gain in most RAG systems. The **access-control filter is applied here, in the query**, never left to the LLM. |
| 6 | **Orchestrator** | Decides what this turn needs: small talk, retrieval, a tool call, or a clarifying question | Start with simple routing rules. Move to an agent loop only when the task actually needs several steps, and cap the number of steps. |
| 7 | **Memory** | Short-term: recent turns. Long-term: facts about the user or the task | Keep the last N turns word for word and summarize older ones, so long chats don't blow the context window or the bill. |
| 8 | **Prompt builder** | Puts together system prompt, memory, retrieved chunks and the question within a token budget | Retrieved text goes in clearly marked as **data, not instructions**. Ask for citations to chunk IDs so answers can be checked. |
| 9 | **LLM layer** | Generates the answer | A router: a small model for easy turns, a bigger one for hard ones, and a fallback provider when one is down or rate-limited. Structured output (JSON schema) wherever code reads the answer. |
| 10 | **Tools** | Lets the bot act: look up an order, run a query, create a ticket | Each tool gets the narrowest permission possible. Read tools run freely; write or delete tools need the user to confirm. The tool runs as **the user**, not as an all-powerful service account. |
| 11 | **Guardrails** | Checks on the way in and on the way out | In: prompt-injection detection, PII redaction, topic limits. Out: grounding check (is the answer supported by the retrieved chunks?), secret and PII leak scan, safe rendering of links and markdown. |
| 12 | **Observability and evaluation** | Traces every step, tracks latency and cost, measures quality | A fixed test set of real questions with known good answers, run on every prompt or model change. Track faithfulness, answer relevance and retrieval hit rate. Thumbs up or down from users feeds back into the test set. |
| 13 | **Caching** | Avoids paying twice for the same work | Provider prompt caching for the long fixed system prompt. A semantic cache for frequent identical questions, scoped per user or tenant so one user's cached answer never leaks to another. |

### What happens in one turn

1. The user asks "Why was my pod's outbound connection blocked yesterday?" The gateway checks the session token and the user's rate limit.
2. Input guardrails scan for injection patterns and redact anything that looks like a secret or personal data.
3. The orchestrator loads the last few turns and decides this needs retrieval (policy docs) **and** a tool (fetch yesterday's alerts for this user's cluster).
4. The retriever runs hybrid search with a filter `tenant = this user's org`, takes the top 50, reranks to the top 5.
5. The tool runs with the user's own permissions and returns the matching alert.
6. The prompt builder puts it together: system rules, summary of the chat so far, 5 chunks marked as reference data, the alert JSON, and the question.
7. The model answers with citations. Output guardrails check that each claim maps to a cited chunk and that no secret or another tenant's data is in the text.
8. The answer streams to the user. The whole trace (chunks used, tool calls, tokens, latency, cost) is logged for evals and audit.

### The security layer, because this is where chatbots actually fail

Since the role is AI security, here is how I'd map the main risks from the [OWASP Top 10 for LLM Applications (2025)](https://genai.owasp.org/llm-top-10/) onto the components above.

| Risk | How it shows up in a chatbot | Control, and where it lives |
|---|---|---|
| **LLM01 Prompt injection** (direct and indirect) | A user types "ignore your rules", or a document or web page the bot retrieves contains hidden instructions | Mark retrieved and tool content as untrusted data (8). Injection classifier on input (11). Above all, design so that a successful injection **can't do much**: least-privilege tools and confirmation for writes (10). |
| **LLM02 Sensitive information disclosure** | Bot quotes another customer's document or a secret that was in the index | ACL filter at retrieval time (5), PII and secret scrubbing at ingestion (2), leak scan on output (11). |
| **LLM05 Improper output handling** | Model output rendered as HTML runs a script, or is passed straight into SQL or a shell | Treat model output like user input: escape it, parameterize it, never `eval` it. |
| **LLM06 Excessive agency** | Bot has a "delete" tool and a service account with admin rights | Narrow tools, per-role allow and deny lists, human approval for destructive actions, audit every call. |
| **LLM07 System prompt leakage** | User extracts the system prompt and finds an API key or internal rules in it | Never put secrets in prompts. Assume the system prompt is public. |
| **LLM08 Vector and embedding weaknesses** | Poisoned documents in the index, or one tenant's vectors searchable by another | Control who can write to the index, keep provenance per chunk, enforce tenant isolation in the DB itself. |
| **LLM10 Unbounded consumption** | Someone loops the bot or sends huge inputs to run up the bill | Rate limits and token caps per user (1), max agent steps (6), cost alerts (12). |

I built several of these controls in my [MCP Gateway](https://github.com/harshgupta170704/MCP-Gateway-on-Kubernetes): per-role tool allow and deny lists enforced in both `tools/list` and `tools/call`, an audit log of every tool call, a kill switch per upstream server, an SSRF guard on server URLs, and a chat agent that runs with the logged-in user's identity instead of a shared account.

### How I'd build it in practice

I wouldn't build all 13 boxes on day one. The order I'd follow:

1. **Week 1:** ingestion, one embedding model, a vector DB, a single LLM, citations. Write 50 real test questions with expected answers **before** tuning anything.
2. **Then:** hybrid search and a reranker (biggest quality jump), conversation memory with summarization, streaming.
3. **Before real users:** access control in retrieval, guardrails, rate limits, tracing, the eval set running in CI.
4. **Only if needed:** tools and agent loops, model routing, semantic cache.

In my YouTube AI Assistant the first version stuffed the whole transcript into the prompt. It broke on long videos and cost too much. Moving to chunked retrieval (ChromaDB) fixed both, and adding a provider fallback chain was what made it reliable on free API tiers.

---

## Q3. Vector databases

### What they are

An embedding model turns a piece of text (or an image, or audio) into a list of numbers, a vector, usually 384 to 3072 numbers long. It's trained so that things with similar meaning end up close together. "Container escaped to host" and "breakout from pod to node" have almost no words in common, but their vectors are close.

A vector database stores these vectors and answers one question fast: **"which stored vectors are closest to this one?"** Closeness is measured with cosine similarity (the angle between vectors, most common for text), dot product, or Euclidean distance.

### Why a normal index doesn't work

A B-tree index works because numbers and strings can be sorted. Vectors can't be sorted in a way that keeps neighbours together in 768 dimensions. The exact way is to compare the query with every stored vector. For 10 million vectors of 768 dimensions that's about 7.7 billion multiply-adds per query. That's too slow when you need an answer in milliseconds, many times a second.

So vector DBs use **approximate nearest neighbour (ANN)** indexes. They give up a little accuracy (they might miss 1 or 2 of the true top 10) for a 100x or bigger speedup.

| Index | Idea | Good at | Trade-off |
|---|---|---|---|
| **HNSW** (Hierarchical Navigable Small World) | A layered graph. Top layers have few nodes with long links for big jumps, bottom layers have all nodes with short links. Search starts at the top and greedily walks closer. | Best recall vs latency for most workloads, handles inserts well | Uses a lot of memory (the graph links on top of the vectors). Deletes are awkward. |
| **IVF** (inverted file) | Cluster all vectors (k-means) into, say, 4,096 buckets. At query time only search the nearest few buckets. | Large datasets, lower memory | Needs training on the data. Recall drops if the query sits on a cluster edge. |
| **PQ / quantization** | Compress each vector, from 32-bit floats to 8-bit ints, or to a few bytes with product quantization | Fitting 4x to 32x more vectors in RAM | Some loss in accuracy, usually fixed by re-scoring the top results with the full vectors |

Main tuning knobs for HNSW are `M` (links per node), `ef_construct` (build quality) and `ef` (how wide the search is at query time). Raising `ef` gives better recall but slower queries, and you tune it against a recall target on your own data.

### What makes it a database and not just an index

[FAISS](https://github.com/facebookresearch/faiss) is an excellent ANN **library**, but production needs more than an index:

- **Metadata filtering:** "nearest vectors **where** tenant = X and severity = high and date > last week". Doing this well is hard. If you filter after the ANN search you may get 0 results back; if you filter before, you lose the index speed. Good vector DBs build the filter into the graph search itself.
- **CRUD:** upsert and delete single points while serving traffic.
- **Hybrid search:** combine vector similarity with keyword (BM25 or sparse vector) scores.
- **Persistence, replication, snapshots, sharding.**
- **Multi-tenancy and access control.**

### The landscape

| | Type | Where it fits best | Where it struggles |
|---|---|---|---|
| **FAISS** | Library (C++, Python) | Research, offline batch search, building block | No server, weak filtering, no built-in persistence or CRUD story |
| **Chroma** | Embedded or simple server | Prototypes, local apps (I used it in the YouTube assistant) | Large multi-tenant production deployments |
| **pgvector** | Postgres extension | You already run Postgres and have up to a few million vectors; you want joins and transactions with your normal data | Filtered search quality at large scale (improved by iterative index scans in 0.8), scaling vectors separately from the app DB |
| **Qdrant** | Dedicated DB (Rust), self-hosted or cloud | Heavy metadata filtering, multi-tenancy, self-hosting, quantization | Another system to operate if pgvector would have been enough |
| **Weaviate** | Dedicated DB (Go) | Built-in hybrid BM25 plus vector, native multi-tenancy, modules that call embedding models | Heavier to run and tune than Qdrant for a small team |
| **Milvus** | Distributed DB | Billions of vectors, GPU indexes | Many moving parts (etcd, object storage, a log or message queue), overkill below a few hundred million |
| **Pinecone** | Managed SaaS | Zero ops, scales automatically | Data lives in the vendor's cloud by default, and cost grows with scale |

### My pick for a hypothetical problem

**The problem.** A cloud security company runs a runtime-protection agent on its customers' Kubernetes clusters. The agent raises alerts: a process ran that shouldn't have, a file was read, an outbound connection was blocked by policy. Analysts drown in these. I want to build a **"have we seen this before?" triage assistant**. When a new alert comes in, it pulls up the most similar past alerts from **the same customer** and how they were resolved (false positive, real incident, policy tuned), plus the relevant advisory and runbook text. Then an LLM drafts a triage note.

**Requirements:**

| Requirement | Number or detail |
|---|---|
| Data | about 200 customers, about 50 million alert embeddings (90 days retention), plus about 300,000 chunks of advisories and runbooks |
| Isolation | One customer must **never** see another customer's alerts. This is a hard rule, not a preference. |
| Filters on every query | tenant, cluster, namespace, severity, time range, resolution status |
| Exact terms | CVE IDs (`CVE-2024-3094`), binary paths (`/usr/bin/nc`), and policy names must match exactly, where pure embeddings are weak |
| Latency | p95 under 100 ms for retrieval, since it sits inside an analyst's workflow |
| Write pattern | Constant inserts all day, and daily deletion of anything older than 90 days |
| Deployment | Must be self-hostable inside the vendor's own Kubernetes or a customer's private cloud, because security telemetry often can't leave it |

**Sizing it first.** With 768-dimension embeddings stored as float32, each vector is 768 x 4 = 3,072 bytes. 50 million of them is about **154 GB** of raw vectors, before the HNSW graph (roughly 6 GB more at M = 16). Keeping all of that in RAM gets expensive. With int8 scalar quantization it's about **38 GB**. With binary quantization it's about **5 GB**, with the full vectors kept on disk to re-score the top candidates. So quantization support isn't a nice-to-have here. It decides the hardware bill.

**My choice: [Qdrant](https://qdrant.tech/).**

| What I need | Why Qdrant fits |
|---|---|
| Filtering on every query without losing recall | Payload (metadata) indexes are used inside the HNSW search itself, so a strict filter like "this tenant, last 7 days, high severity" doesn't return empty or partial results the way post-filtering does |
| Tenant isolation at 200 customers | One collection, with `tenant_id` as a payload index marked as the tenant key, so Qdrant lays out data per tenant. The application **always** adds the tenant filter in the backend from the authenticated session, never from anything the LLM or the user typed. |
| Exact CVE IDs and binary paths | Dense and sparse vectors in the same point, and a query API that fuses both (reciprocal rank fusion). That gives hybrid search without running Elasticsearch next to it. |
| 154 GB of raw vectors | Scalar, binary and product quantization built in, with re-scoring from the original vectors on disk |
| Constant writes and daily retention deletes | Upserts and delete-by-filter (`timestamp < now - 90d`) are normal operations, not rebuilds |
| Self-hosted in Kubernetes, possibly air-gapped | Single Rust binary, official Helm chart, Apache 2.0 license, no external dependencies like etcd or Kafka |
| Security of the store itself | API keys with JWT-based role access (read-only keys for the query service), TLS between nodes, snapshots for backup |

**Why not the others, for this problem specifically:**

- **pgvector:** my first choice if this were 2 million vectors in a product that already runs Postgres. At 50 million vectors, with a constant write stream and a filter on every query, I'd rather keep that load off the transactional database and use an engine built for filtered ANN.
- **Pinecone:** easiest to run, but security telemetry leaving the company's own cloud is a non-starter for many of these customers.
- **Milvus:** built for billions of vectors. At 50 million it brings etcd, object storage and a message queue to operate for scale we don't need.
- **Weaviate:** a close second. Native multi-tenancy and built-in BM25 hybrid fit well. I chose Qdrant for the lighter operations footprint and the way filters are built into the graph search, but I'd benchmark both on a sample of real alerts before committing.
- **Chroma / FAISS:** great for the prototype (I'd use Chroma for the first demo week), not for this production setup.

**How I'd design it:**

```mermaid
flowchart TB
    A[New alert] --> N[Normalize: process, path, policy, container image]
    N --> EM[Embed: dense + sparse]
    EM --> Q{{Qdrant query<br/>filter: tenant from session,<br/>time, severity}}
    Q --> RR[Rerank top 50 to top 5]
    RR --> LLM[LLM drafts triage note<br/>with citations]
    LLM --> AN[Analyst confirms or corrects]
    AN -->|resolution label| UP[Upsert point with resolution]
    UP --> Q
```

- **Point:** `{ dense: [768], sparse: {...}, payload: { tenant_id, cluster, namespace, severity, policy, process, ts, resolution } }`. Payload indexes on `tenant_id` (tenant key), `ts`, `severity`, `resolution`.
- **What gets embedded:** a normalized text form of the alert (process, parent process, file path, destination, policy that fired), not the raw JSON. Raw JSON embeds badly, because the keys repeat in every alert and drown out the values that differ.
- **Feedback loop:** when an analyst marks an alert as a false positive or a real incident, that label goes into the payload, so the next similar alert comes with "last 4 similar alerts were all false positives from the nightly backup job".
- **Security of the vector store:** embeddings can be partly inverted back to the original text, so I treat them as being as sensitive as the alerts themselves (encrypted volumes, TLS, the same retention). The query service gets a read-only key. Only the ingestion service can write, which closes off index poisoning through the chat path.

**When I'd change my mind:** if a benchmark on real alerts showed Weaviate's hybrid ranking clearly better for exact-term-heavy queries, or if the data turned out to be small enough (under about 5 million vectors) for pgvector next to the existing database.
