"""Tenant-isolated Pinecone vector storage.

Configure PINECONE_INDEX_HOST for an existing dense-vector index whose dimension
matches the Azure embedding deployment. Use cosine metric for text similarity.
The application does not create or delete remote indexes automatically.
"""
