FROM python:3.11-slim

WORKDIR /app
ENV PIP_NO_CACHE_DIR=1 PYTHONUNBUFFERED=1
COPY requirements.txt requirements-rag.txt ./
# CPU-only torch: the default wheel bundles CUDA and adds several GB the server never uses.
RUN pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu \
 && pip install -r requirements-rag.txt

# Pinned embedding model, downloaded once into its own layer so code changes do not re-download it.
ARG E5_REVISION=614241f622f53c4eeff9890bdc4f31cfecc418b3
RUN python -c "from sentence_transformers import SentenceTransformer as S; \
S('intfloat/multilingual-e5-small', revision='${E5_REVISION}', cache_folder='.model-cache', device='cpu', token=False)"

# The vector index is built from the repository's public knowledge, offline against the pinned model.
COPY gameweaver/ gameweaver/
COPY knowledge/ knowledge/
COPY scripts/build_knowledge_index.py scripts/
RUN python scripts/build_knowledge_index.py --revision "${E5_REVISION}"

COPY . .
ENV GAMEWEAVER_HOST=0.0.0.0 HF_HUB_OFFLINE=1
EXPOSE 8000
CMD ["sh", "-c", "python migrate.py && python app.py"]
