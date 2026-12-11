"""Enterprise and department isolated Pinecone document storage.

Configure PINECONE_INDEX_HOST for an existing dense-vector index whose dimension
matches the Azure embedding deployment. Use cosine metric for text similarity.
Namespaces are derived from verified enterprise and department memberships.
The application does not create or delete remote indexes automatically.
"""
