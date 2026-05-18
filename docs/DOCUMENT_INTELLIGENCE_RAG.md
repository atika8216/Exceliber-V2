# Document Intelligence → RAG / Knowledge Assistant Recipe

This is the one-shot recipe for plugging the Delta tables produced by
Flow C ([`docs/DOCUMENT_INTELLIGENCE.md`](./DOCUMENT_INTELLIGENCE.md))
into Databricks Vector Search and a Knowledge Assistant.

The recipe is **infrastructure only** — no Exceliber code is required.
Run these steps once per (catalog, schema) pair after `exceliber_documents`
and `exceliber_document_chunks` have at least one row.

---

## Prerequisites

| Resource                         | Why                                              |
|----------------------------------|--------------------------------------------------|
| Unity Catalog with VARIANT       | Required for `chunk_metadata` JSON path filters  |
| Vector Search endpoint           | Hosts the index                                  |
| Embedding endpoint               | `databricks-gte-large-en` works out of the box   |
| Workspace permissions to create indices and Knowledge Assistant agents | |

Verify CDF is on (the writer turns it on by default):

```sql
SHOW TBLPROPERTIES <cat>.<sch>.exceliber_documents ('delta.enableChangeDataFeed');
-- expect: true
```

---

## Step 1 — Create the Vector Search index

We index the **chunks** table, not the primary documents table. Each
chunk is a self-contained piece of retrievable text (summary, section,
or object).

```python
from databricks.vector_search.client import VectorSearchClient

vsc = VectorSearchClient()

vsc.create_delta_sync_index(
    endpoint_name="vs-endpoint",                # <- your endpoint
    source_table_name="<cat>.<sch>.exceliber_document_chunks",
    index_name="<cat>.<sch>.exceliber_document_chunks_idx",
    pipeline_type="TRIGGERED",                  # or CONTINUOUS
    primary_key="chunk_id",
    embedding_source_column="chunk_text",
    embedding_model_endpoint_name="databricks-gte-large-en",
)
```

Triggered pipelines re-sync on demand; switch to `CONTINUOUS` once the
load pattern is steady.

### Optional: filter columns

To filter by document at query time, expose `doc_id` and `chunk_type` as
columns Vector Search can filter on. They're already columns in the table
so no extra work is needed.

---

## Step 2 — Verify retrieval

```python
results = vsc.get_index(
    endpoint_name="vs-endpoint",
    index_name="<cat>.<sch>.exceliber_document_chunks_idx",
).similarity_search(
    query_text="Show me the customer name on the order form",
    columns=["chunk_id", "doc_id", "chunk_type", "chunk_text"],
    num_results=5,
)
print(results)
```

You should see the summary chunk first, then any matching section/object
chunks.

---

## Step 3 — Build a Knowledge Assistant agent

In the Databricks UI:

1. **Machine Learning → Agent Bricks → Knowledge Assistant**.
2. **+ Create**.
3. Add a **Knowledge Source**:
   - Type: **Vector Search Index**
   - Index: `<cat>.<sch>.exceliber_document_chunks_idx`
   - Text column: `chunk_text`
   - Document URL column (optional): use a generated link to the source workbook in Volumes.
4. Add a **system prompt** that grounds the agent on the document context:

   > You answer questions about uploaded business forms. Cite the chunk_id
   > of any quoted text. If the answer isn't in the retrieved chunks, say so.

5. **Save → Deploy**.

---

## Step 4 — Hybrid SQL + Vector search (optional)

For analytical questions like "How many forms have a checked 'Approved'
box?", run pure SQL on the primary VARIANT column instead of vectorizing:

```sql
SELECT doc_id, title
FROM <cat>.<sch>.exceliber_documents,
     LATERAL VARIANT_EXPLODE(objects) AS o
WHERE o.value:type::STRING = 'checkbox'
  AND o.value:value::STRING = 'checked'
  AND o.value:label::STRING ILIKE '%Approved%';
```

Use the Knowledge Assistant for **lookup** queries
("What's the order date on form abc-123?") and SQL for **aggregate**
queries.

---

## Cost & Latency Cheatsheet

| Operation               | Typical latency | Cost driver        |
|-------------------------|------------------|---------------------|
| Vision extraction (`ai_query` multimodal) | 5-15s | Per call to Llama 4 Maverick |
| Delta write             | 1-3s             | Warehouse DBUs      |
| Vector Search query     | <500ms           | VS endpoint DBUs    |
| KA conversation turn    | 2-6s             | LLM + retrieval     |

For workshop-sized demos (<100 documents), expect a fully built
end-to-end RAG of < $5/day on standard infrastructure.

---

## Cleanup

```sql
-- Vector Search
DROP INDEX <cat>.<sch>.exceliber_document_chunks_idx;

-- Tables
DROP TABLE <cat>.<sch>.exceliber_document_chunks;
DROP TABLE <cat>.<sch>.exceliber_documents;
```

Delete the Knowledge Assistant from the UI.
