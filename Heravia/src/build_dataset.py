import json

# Tuple format:
# (tool_id, name, description, tasks, license, is_open_source, developer, dev_type, github_repo, depends_on, integrates_with, alternatives)
RAW_TOOLS = [
    # --- 1. VECTOR DATABASES & SEARCH (15) ---
    ("chromadb", "ChromaDB", "Open-source AI-native embedding database for semantic search and RAG.", ["Vector Storage", "Semantic Search"], "Apache-2.0", True, "Chroma", "Open-Source", "chroma-core/chroma", ["sqlite", "onnxruntime"], ["langchain", "llamaindex"], ["qdrant", "pinecone", "lancedb"]),
    ("qdrant", "Qdrant", "High-performance open-source vector similarity search engine written in Rust.", ["Vector Storage", "Semantic Search"], "Apache-2.0", True, "Qdrant", "Open-Source", "qdrant/qdrant", [], ["langchain", "llamaindex", "haystack"], ["chromadb", "milvus", "pinecone"]),
    ("pinecone", "Pinecone", "Managed cloud-native vector database for production similarity search.", ["Vector Storage", "Semantic Search"], "Proprietary", False, "Pinecone", "Corporate", "", [], ["langchain", "llamaindex", "dify"], ["qdrant", "chromadb", "milvus"]),
    ("milvus", "Milvus", "Cloud-native distributed open-source vector database built for billion-scale embeddings.", ["Vector Storage", "Semantic Search"], "Apache-2.0", True, "Zilliz", "Open-Source", "milvus-io/milvus", ["etcd", "minio"], ["langchain", "llamaindex"], ["qdrant", "weaviate", "pinecone"]),
    ("weaviate", "Weaviate", "Open-source vector database with native hybrid BM25 and semantic search.", ["Vector Storage", "Hybrid Search"], "BSD-3-Clause", True, "Weaviate", "Open-Source", "weaviate/weaviate", [], ["langchain", "llamaindex", "dspy"], ["qdrant", "milvus", "pinecone"]),
    ("lancedb", "LanceDB", "Serverless developer-friendly embedded vector database built on Lance columnar format.", ["Vector Storage", "Multimodal Search"], "Apache-2.0", True, "LanceDB", "Open-Source", "lancedb/lancedb", ["pyarrow"], ["langchain", "llamaindex"], ["chromadb", "qdrant", "faiss"]),
    ("faiss", "FAISS", "Meta library for efficient similarity search and clustering of dense vectors.", ["Vector Storage", "ANN Search"], "MIT", True, "Meta", "Corporate", "facebookresearch/faiss", ["numpy"], ["langchain", "llamaindex"], ["hnswlib", "usearch", "qdrant"]),
    ("pgvector", "pgvector", "Open-source vector similarity search extension for PostgreSQL.", ["Vector Storage", "SQL Search"], "PostgreSQL", True, "Community", "Open-Source", "pgvector/pgvector", ["postgresql"], ["supabase", "langchain"], ["qdrant", "chromadb", "pinecone"]),
    ("vespa", "Vespa", "Open-source big data serving engine supporting vector, lexical, and tensor ranking.", ["Hybrid Search", "Vector Storage"], "Apache-2.0", True, "Vespa", "Open-Source", "vespa-engine/vespa", [], ["langchain"], ["weaviate", "qdrant", "elasticsearch"]),
    ("marqo", "Marqo", "End-to-end open-source tensor search engine with built-in multimodal embedding generation.", ["Multimodal Search", "Vector Storage"], "Apache-2.0", True, "Marqo", "Open-Source", "marqo-ai/marqo", ["pytorch"], ["langchain"], ["weaviate", "qdrant"]),
    ("hnswlib", "hnswlib", "Header-only C++/Python library for fast approximate nearest neighbor search.", ["ANN Search"], "Apache-2.0", True, "Community", "Open-Source", "nmslib/hnswlib", ["numpy"], ["chromadb"], ["faiss", "usearch"]),
    ("usearch", "USearch", "Lightweight single-file vector search engine with SIMD hardware acceleration.", ["ANN Search", "Vector Storage"], "Apache-2.0", True, "Unum", "Open-Source", "unum-cloud/usearch", ["numpy"], ["lancedb"], ["faiss", "hnswlib"]),
    ("turbopuffer", "turbopuffer", "Serverless vector and full-text search engine built on object storage.", ["Vector Storage", "Hybrid Search"], "Proprietary", False, "turbopuffer", "Corporate", "", [], ["langchain"], ["lancedb", "qdrant", "pinecone"]),
    ("vald", "Vald", "Highly scalable distributed fast approximate nearest neighbor dense vector search engine.", ["Vector Storage", "ANN Search"], "Apache-2.0", True, "Yahoo Japan", "Open-Source", "vdaas/vald", [], [], ["milvus", "qdrant"]),
    ("meilisearch", "Meilisearch", "Lightning-fast open-source full-text and hybrid semantic search engine.", ["Hybrid Search", "Semantic Search"], "MIT", True, "Meilisearch", "Open-Source", "meilisearch/meilisearch", [], ["langchain"], ["weaviate", "vespa"]),

    # --- 2. RAG & AGENT ORCHESTRATION (18) ---
    ("langchain", "LangChain", "Framework for developing applications and chains powered by large language models.", ["Agent Orchestration", "RAG"], "MIT", True, "LangChain", "Corporate", "langchain-ai/langchain", ["pydantic"], ["chromadb", "qdrant", "pinecone", "langsmith"], ["llamaindex", "haystack", "dspy"]),
    ("langgraph", "LangGraph", "Library for building stateful, cyclic multi-actor agent workflows with LLMs.", ["Agent Orchestration", "Multi-Agent"], "MIT", True, "LangChain", "Corporate", "langchain-ai/langgraph", ["langchain"], ["langsmith", "chromadb"], ["crewai", "autogen", "pydantic-ai"]),
    ("llamaindex", "LlamaIndex", "Data framework for connecting custom data sources to LLMs for RAG and agents.", ["RAG", "Agent Orchestration"], "MIT", True, "LlamaIndex", "Corporate", "run-llama/llama_index", ["pydantic"], ["chromadb", "qdrant", "pinecone", "neo4j"], ["langchain", "haystack", "dspy"]),
    ("haystack", "Haystack", "End-to-end open-source NLP and RAG framework by deepset for production pipelines.", ["RAG", "Semantic Search"], "Apache-2.0", True, "deepset", "Open-Source", "deepset-ai/haystack", ["pydantic"], ["qdrant", "weaviate", "elasticsearch"], ["langchain", "llamaindex"]),
    ("dspy", "DSPy", "Stanford framework for algorithmically optimizing LM prompts and weights.", ["Prompt Optimization", "RAG"], "MIT", True, "Stanford NLP", "Open-Source", "stanfordnlp/dspy", ["pydantic", "litellm"], ["weaviate", "qdrant", "chromadb"], ["langchain", "llamaindex"]),
    ("crewai", "CrewAI", "Framework for orchestrating role-playing autonomous AI agents.", ["Multi-Agent", "Agent Orchestration"], "MIT", True, "CrewAI", "Corporate", "crewAIInc/crewAI", ["pydantic", "litellm"], ["chromadb", "langchain"], ["langgraph", "autogen", "smolagents"]),
    ("autogen", "AutoGen", "Microsoft programming framework for multi-agent conversation and tool execution.", ["Multi-Agent", "Agent Orchestration"], "MIT", True, "Microsoft", "Corporate", "microsoft/autogen", ["pydantic"], ["chromadb", "qdrant"], ["langgraph", "crewai", "agno"]),
    ("pydantic-ai", "PydanticAI", "Type-safe Python agent framework built by the Pydantic team for production GenAI.", ["Agent Orchestration", "Structured Output"], "MIT", True, "Pydantic", "Open-Source", "pydantic/pydantic-ai", ["pydantic"], ["logfire", "qdrant"], ["langgraph", "instructor", "smolagents"]),
    ("smolagents", "smolagents", "Hugging Face lightweight library for building code-executing AI agents.", ["Agent Orchestration", "Code Execution"], "Apache-2.0", True, "Hugging Face", "Open-Source", "huggingface/smolagents", ["transformers"], ["litellm"], ["pydantic-ai", "crewai", "langgraph"]),
    ("agno", "Agno", "Lightweight high-speed multi-modal agent framework (formerly Phidata).", ["Agent Orchestration", "Multi-Agent"], "MPL-2.0", True, "Agno", "Open-Source", "agno-agi/agno", ["pydantic"], ["lancedb", "qdrant", "pgvector"], ["crewai", "langgraph", "pydantic-ai"]),
    ("dify", "Dify", "Open-source LLM app development platform combining visual workflows and RAG.", ["Visual Workflows", "RAG"], "Apache-2.0", True, "LangGenius", "Open-Source", "langgenius/dify", ["postgresql"], ["qdrant", "weaviate", "pinecone"], ["flowise", "n8n", "anythingllm"]),
    ("flowise", "Flowise", "Drag-and-drop visual UI to build customized LLM flows and agents.", ["Visual Workflows", "Agent Orchestration"], "Apache-2.0", True, "FlowiseAI", "Open-Source", "FlowiseAI/Flowise", ["langchain"], ["pinecone", "chromadb", "qdrant"], ["dify", "langflow", "n8n"]),
    ("langflow", "Langflow", "Visual low-code builder for multi-agent and RAG applications.", ["Visual Workflows", "RAG"], "MIT", True, "DataStax", "Corporate", "langflow-ai/langflow", ["langchain"], ["chromadb", "qdrant"], ["flowise", "dify"]),
    ("n8n", "n8n", "Workflow automation platform with native AI agent and vector store nodes.", ["Visual Workflows", "Automation"], "Sustainable Use", False, "n8n", "Corporate", "n8n-io/n8n", [], ["pinecone", "qdrant", "supabase"], ["dify", "flowise"]),
    ("anythingllm", "AnythingLLM", "All-in-one desktop and Docker application for private document RAG and agents.", ["RAG", "Local AI UI"], "MIT", True, "Mintplex Labs", "Open-Source", "Mintplex-Labs/anything-llm", ["lancedb"], ["ollama", "chromadb", "qdrant"], ["open-webui", "dify"]),
    ("graphrag", "Microsoft GraphRAG", "Modular graph-based RAG system using LLM entity extraction and Leiden summaries.", ["Graph-RAG", "Knowledge Graph"], "MIT", True, "Microsoft", "Corporate", "microsoft/graphrag", ["lancedb", "networkx"], ["litellm"], ["lightrag", "llamaindex"]),
    ("lightrag", "LightRAG", "Fast and lightweight dual-level graph retrieval-augmented generation framework.", ["Graph-RAG", "Knowledge Graph"], "MIT", True, "HKUDS", "Open-Source", "HKUDS/LightRAG", ["networkx"], ["neo4j", "qdrant"], ["graphrag", "llamaindex"]),
    ("instructor", "Instructor", "Structured outputs for LLMs powered by Pydantic validation and retries.", ["Structured Output"], "MIT", True, "Jason Liu", "Open-Source", "jxnl/instructor", ["pydantic"], ["litellm"], ["outlines", "pydantic-ai"]),

    # --- 3. LLM SERVING, INFERENCE & ROUTING (14) ---
    ("vllm", "vLLM", "High-throughput and memory-efficient inference engine for LLMs using PagedAttention.", ["LLM Inference", "Model Serving"], "Apache-2.0", True, "vLLM Team", "Open-Source", "vllm-project/vllm", ["pytorch"], ["litellm", "langchain", "ray"], ["sglang", "tgi", "ollama"]),
    ("sglang", "SGLang", "Fast serving framework for LLMs and vision-language models with RadixAttention.", ["LLM Inference", "Model Serving"], "Apache-2.0", True, "LMSYS", "Open-Source", "sgl-project/sglang", ["pytorch"], ["litellm"], ["vllm", "tgi"]),
    ("ollama", "Ollama", "Developer-friendly local LLM runner and server for macOS, Linux, and Windows.", ["Local Inference", "Model Serving"], "MIT", True, "Ollama", "Corporate", "ollama/ollama", ["llama-cpp"], ["open-webui", "langchain", "anythingllm"], ["llama-cpp", "lm-studio", "vllm"]),
    ("llama-cpp", "llama.cpp", "C/C++ inference engine for running quantized LLMs on CPU and consumer GPUs.", ["Local Inference", "LLM Inference"], "MIT", True, "Georgi Gerganov", "Open-Source", "ggerganov/llama.cpp", [], ["ollama", "langchain"], ["vllm", "ollama", "exllamav2"]),
    ("tgi", "Text Generation Inference", "Hugging Face Rust/Python toolkit for deploying and serving LLMs in production.", ["LLM Inference", "Model Serving"], "HFOIL", False, "Hugging Face", "Corporate", "huggingface/text-generation-inference", ["pytorch", "transformers"], ["langchain"], ["vllm", "sglang"]),
    ("litellm", "LiteLLM", "Unified Python SDK and proxy gateway calling 100+ LLM APIs in OpenAI format.", ["LLM Gateway", "API Routing"], "MIT", True, "BerriAI", "Open-Source", "BerriAI/litellm", ["pydantic"], ["langfuse", "dspy", "crewai"], ["portkey", "openrouter"]),
    ("open-webui", "Open WebUI", "Extensible self-hosted web interface for Ollama and OpenAI-compatible APIs.", ["Local AI UI", "RAG"], "Open WebUI License", True, "Open WebUI", "Open-Source", "open-webui/open-webui", ["chromadb"], ["ollama", "litellm"], ["anythingllm", "librechat"]),
    ("lm-studio", "LM Studio", "Proprietary desktop application for discovering and running local GGUF/MLX models.", ["Local Inference", "Local AI UI"], "Proprietary", False, "LM Studio", "Corporate", "", ["llama-cpp"], ["langchain"], ["ollama", "jan", "open-webui"]),
    ("jan", "Jan", "Open-source offline-first desktop alternative to ChatGPT running local models.", ["Local Inference", "Local AI UI"], "AGPL-3.0", True, "Menlo Research", "Open-Source", "janhq/jan", ["llama-cpp"], [], ["lm-studio", "ollama", "open-webui"]),
    ("outlines", "Outlines", "Structured text generation library guaranteeing valid JSON/regex from LLMs.", ["Structured Output", "LLM Inference"], "Apache-2.0", True, "dottxt", "Open-Source", "dottxt-ai/outlines", ["pytorch"], ["vllm", "llama-cpp"], ["instructor", "guidance"]),
    ("exllamav2", "ExLlamaV2", "Fast quantized inference library for running modern LLMs on consumer GPUs.", ["Local Inference", "LLM Inference"], "MIT", True, "turboderp", "Open-Source", "turboderp/exllamav2", ["pytorch"], [], ["llama-cpp", "vllm"]),
    ("portkey", "Portkey AI Gateway", "Fast AI gateway with caching, fallbacks, guardrails, and observability.", ["LLM Gateway", "Observability"], "MIT", True, "Portkey", "Corporate", "Portkey-AI/gateway", [], ["langchain", "llamaindex"], ["litellm"]),
    ("ray", "Ray", "Unified distributed compute framework for scaling AI training and model serving.", ["Distributed Compute", "Model Serving"], "Apache-2.0", True, "Anyscale", "Corporate", "ray-project/ray", [], ["vllm", "pytorch"], ["modal", "bentoml"]),
    ("bentoml", "BentoML", "Python framework for building and shipping scalable AI inference APIs.", ["Model Serving", "MLOps"], "Apache-2.0", True, "BentoML", "Open-Source", "bentoml/BentoML", ["pydantic"], ["vllm", "pytorch"], ["ray", "triton"]),

    # --- 4. AI CODING AGENTS & DEV TOOLS (12) ---
    ("cursor", "Cursor", "Proprietary AI-native code editor forked from VS Code with agentic refactoring.", ["AI Coding", "IDE"], "Proprietary", False, "Anysphere", "Corporate", "", [], [], ["cline", "continue", "zed", "aider"]),
    ("cline", "Cline", "Open-source autonomous coding agent extension for VS Code with BYOK support.", ["AI Coding", "Agent Orchestration"], "Apache-2.0", True, "Cline", "Open-Source", "cline/cline", [], ["ollama", "litellm"], ["cursor", "continue", "aider"]),
    ("continue", "Continue", "Open-source AI code assistant for VS Code and JetBrains with custom models.", ["AI Coding", "IDE"], "Apache-2.0", True, "Continue", "Open-Source", "continuedev/continue", [], ["ollama", "vllm"], ["cursor", "cline", "copilot"]),
    ("aider", "Aider", "Terminal-based AI pair programming tool integrated directly with Git commits.", ["AI Coding", "CLI Agent"], "Apache-2.0", True, "Paul Gauthier", "Open-Source", "Aider-AI/aider", ["litellm"], ["ollama"], ["cline", "openhands", "claude-code"]),
    ("openhands", "OpenHands", "Open-source platform for autonomous software engineering agents (formerly OpenDevin).", ["AI Coding", "Autonomous Agent"], "MIT", True, "All Hands AI", "Open-Source", "All-Hands-AI/OpenHands", ["litellm"], [], ["aider", "swe-agent", "cline"]),
    ("swe-agent", "SWE-agent", "Princeton autonomous agent that turns LLMs into GitHub issue-fixing engineers.", ["AI Coding", "Autonomous Agent"], "MIT", True, "Princeton NLP", "Open-Source", "SWE-agent/SWE-agent", ["litellm"], [], ["openhands", "aider"]),
    ("zed", "Zed", "High-performance open-source native code editor written in Rust with AI assistant.", ["IDE", "AI Coding"], "GPL-3.0", True, "Zed Industries", "Open-Source", "zed-industries/zed", [], ["ollama"], ["cursor", "continue"]),
    ("copilot", "GitHub Copilot", "Proprietary AI coding assistant integrated into VS Code, JetBrains, and GitHub.", ["AI Coding", "IDE"], "Proprietary", False, "GitHub", "Corporate", "", [], [], ["continue", "cline", "cursor"]),
    ("claude-code", "Claude Code", "Proprietary terminal-native agentic coding tool by Anthropic.", ["AI Coding", "CLI Agent"], "Proprietary", False, "Anthropic", "Corporate", "", [], [], ["aider", "openhands", "cline"]),
    ("e2b", "E2B", "Open-source cloud sandboxes for securely executing AI-generated code.", ["Code Execution", "Agent Sandbox"], "Apache-2.0", True, "E2B", "Corporate", "e2b-dev/e2b", [], ["langchain", "langgraph", "crewai"], ["modal", "daytona"]),
    ("marimo", "marimo", "Reactive open-source Python notebook stored as pure git-friendly Python scripts.", ["Notebooks", "MLOps"], "Apache-2.0", True, "marimo", "Open-Source", "marimo-team/marimo", [], ["pytorch", "chromadb"], ["streamlit", "gradio"]),
    ("gradio", "Gradio", "Open-source Python library for building interactive ML demos and web UIs.", ["Local AI UI", "MLOps"], "Apache-2.0", True, "Hugging Face", "Corporate", "gradio-app/gradio", ["pydantic"], ["transformers", "langchain"], ["streamlit", "marimo"]),

    # --- 5. OBSERVABILITY, EVALUATION & GUARDRAILS (12) ---
    ("langfuse", "Langfuse", "Open-source LLM engineering platform for tracing, prompt management, and evals.", ["Observability", "LLM Evaluation"], "MIT", True, "Langfuse", "Open-Source", "langfuse/langfuse", ["postgresql"], ["langchain", "llamaindex", "litellm"], ["langsmith", "phoenix", "helicone"]),
    ("langsmith", "LangSmith", "Proprietary developer platform for debugging, testing, and monitoring LLM apps.", ["Observability", "LLM Evaluation"], "Proprietary", False, "LangChain", "Corporate", "", [], ["langchain", "langgraph"], ["langfuse", "phoenix", "opik"]),
    ("phoenix", "Arize Phoenix", "Open-source AI observability and evaluation tool built on OpenTelemetry.", ["Observability", "LLM Evaluation"], "ELv2", True, "Arize AI", "Open-Source", "Arize-ai/phoenix", [], ["langchain", "llamaindex", "dspy"], ["langfuse", "langsmith"]),
    ("ragas", "Ragas", "Open-source evaluation framework for measuring RAG faithfulness and relevance.", ["LLM Evaluation", "RAG"], "Apache-2.0", True, "Exploding Gradients", "Open-Source", "explodinggradients/ragas", ["langchain"], ["llamaindex", "langfuse"], ["deepeval", "trulens"]),
    ("deepeval", "DeepEval", "Open-source LLM evaluation framework styled like Pytest for unit testing RAG.", ["LLM Evaluation"], "Apache-2.0", True, "Confident AI", "Open-Source", "confident-ai/deepeval", ["pydantic"], ["langchain", "llamaindex"], ["ragas", "promptfoo"]),
    ("promptfoo", "Promptfoo", "Open-source CLI for testing prompts, evaluating models, and red-teaming LLMs.", ["LLM Evaluation", "AI Security"], "MIT", True, "Promptfoo", "Open-Source", "promptfoo/promptfoo", [], ["ollama", "litellm"], ["deepeval", "ragas"]),
    ("trulens", "TruLens", "Open-source library for systematically evaluating and tracking RAG triad metrics.", ["LLM Evaluation", "Observability"], "MIT", True, "Snowflake", "Corporate", "truera/trulens", [], ["langchain", "llamaindex"], ["ragas", "deepeval"]),
    ("helicone", "Helicone", "Open-source LLM observability proxy for logging costs, latency, and caching.", ["Observability", "LLM Gateway"], "Apache-2.0", True, "Helicone", "Open-Source", "Helicone/helicone", [], ["litellm", "langchain"], ["langfuse", "portkey"]),
    ("opik", "Opik", "Open-source LLM evaluation and tracing platform by Comet.", ["Observability", "LLM Evaluation"], "Apache-2.0", True, "Comet", "Corporate", "comet-ml/opik", [], ["langchain", "llamaindex", "litellm"], ["langfuse", "langsmith"]),
    ("nemo-guardrails", "NeMo Guardrails", "NVIDIA open-source toolkit for adding programmable safety rails to LLM apps.", ["Guardrails", "AI Security"], "Apache-2.0", True, "NVIDIA", "Corporate", "NVIDIA/NeMo-Guardrails", ["langchain"], ["llamaindex"], ["guardrails-ai", "promptfoo"]),
    ("guardrails-ai", "Guardrails AI", "Python framework for validating LLM inputs and outputs against safety validators.", ["Guardrails", "Structured Output"], "Apache-2.0", True, "Guardrails AI", "Open-Source", "guardrails-ai/guardrails", ["pydantic"], ["langchain", "litellm"], ["nemo-guardrails", "instructor"]),
    ("mlflow", "MLflow", "Open-source platform for managing ML lifecycles, experiment tracking, and GenAI traces.", ["MLOps", "Observability"], "Apache-2.0", True, "Databricks", "Corporate", "mlflow/mlflow", [], ["pytorch", "langchain"], ["langfuse", "wandb"]),

    # --- 6. DATA PARSING, EMBEDDINGS & FINE-TUNING (14) ---
    ("docling", "Docling", "IBM open-source document converter parsing PDFs and DOCX into clean Markdown for RAG.", ["Document Parsing", "RAG"], "MIT", True, "IBM", "Corporate", "DS4SD/docling", ["pytorch"], ["langchain", "llamaindex"], ["unstructured", "marker", "pymupdf"]),
    ("unstructured", "Unstructured", "Open-source library for ingesting and preprocessing PDFs, HTML, and Office docs.", ["Document Parsing", "RAG"], "Apache-2.0", True, "Unstructured", "Corporate", "Unstructured-IO/unstructured", [], ["langchain", "llamaindex"], ["docling", "marker"]),
    ("marker", "Marker", "Fast open-source deep-learning PDF-to-Markdown converter with table and math support.", ["Document Parsing", "RAG"], "GPL-3.0", True, "Vik Paruchuri", "Open-Source", "VikParuchuri/marker", ["pytorch"], ["llamaindex"], ["docling", "unstructured"]),
    ("firecrawl", "Firecrawl", "Open-source web crawler turning websites into clean LLM-ready Markdown.", ["Web Scraping", "RAG"], "AGPL-3.0", True, "Mendable", "Corporate", "mendableai/firecrawl", [], ["langchain", "llamaindex", "dify"], ["crawl4ai"]),
    ("crawl4ai", "Crawl4AI", "Open-source asynchronous LLM-friendly web crawler and structured data extractor.", ["Web Scraping", "RAG"], "Apache-2.0", True, "Unclecode", "Open-Source", "unclecode/crawl4ai", [], ["langchain", "llamaindex"], ["firecrawl"]),
    ("sentence-transformers", "Sentence Transformers", "Standard Python library for computing dense text and image embeddings.", ["Embeddings", "Semantic Search"], "Apache-2.0", True, "Hugging Face", "Open-Source", "UKPLab/sentence-transformers", ["pytorch", "transformers"], ["chromadb", "qdrant", "langchain"], ["fastembed", "tei"]),
    ("fastembed", "FastEmbed", "Lightweight fast Python library for generating embeddings via ONNX without PyTorch.", ["Embeddings", "Semantic Search"], "Apache-2.0", True, "Qdrant", "Open-Source", "qdrant/fastembed", ["onnxruntime"], ["qdrant", "chromadb", "llamaindex"], ["sentence-transformers"]),
    ("transformers", "Hugging Face Transformers", "Core open-source library for state-of-the-art pretrained ML models.", ["Model Hub", "Fine-Tuning"], "Apache-2.0", True, "Hugging Face", "Corporate", "huggingface/transformers", ["pytorch"], ["vllm", "peft", "unsloth"], ["mlx"]),
    ("peft", "PEFT", "Hugging Face library for Parameter-Efficient Fine-Tuning (LoRA, QLoRA, DoRA).", ["Fine-Tuning"], "Apache-2.0", True, "Hugging Face", "Corporate", "huggingface/peft", ["pytorch", "transformers"], ["axolotl", "unsloth"], ["unsloth", "torchtune"]),
    ("unsloth", "Unsloth", "Open-source library for 2x faster LLM fine-tuning with 70% less VRAM.", ["Fine-Tuning"], "Apache-2.0", True, "Unsloth AI", "Open-Source", "unslothai/unsloth", ["pytorch", "transformers", "peft"], ["ollama", "vllm"], ["axolotl", "llama-factory"]),
    ("axolotl", "Axolotl", "YAML-driven open-source tool to streamline post-training and fine-tuning of LLMs.", ["Fine-Tuning"], "Apache-2.0", True, "Axolotl AI", "Open-Source", "axolotl-ai-cloud/axolotl", ["pytorch", "transformers", "peft"], ["vllm"], ["unsloth", "llama-factory"]),
    ("llama-factory", "LLaMA-Factory", "Unified open-source framework for zero-code fine-tuning of 100+ LLMs and VLMs.", ["Fine-Tuning"], "Apache-2.0", True, "hiyouga", "Open-Source", "hiyouga/LLaMA-Factory", ["pytorch", "transformers", "peft"], ["vllm"], ["unsloth", "axolotl"]),
    ("pytorch", "PyTorch", "Foundational open-source deep learning tensor and neural network framework.", ["Deep Learning"], "BSD-3-Clause", True, "Linux Foundation", "Open-Source", "pytorch/pytorch", ["numpy"], ["transformers", "vllm", "unsloth"], ["jax", "mlx"]),
    ("neo4j", "Neo4j", "Native graph database platform used for knowledge graphs and Graph-RAG.", ["Knowledge Graph", "Graph-RAG"], "GPL-3.0", True, "Neo4j", "Corporate", "neo4j/neo4j", [], ["langchain", "llamaindex", "lightrag"], ["falkordb", "kuzu"]),

    # --- 7. DEPRECATED, ARCHIVED & STALE "ZOMBIE" TOOLS FOR PILLAR 1 DRIFT (15) ---
    ("babyagi", "BabyAGI", "Early experimental Python script for task-driven autonomous AI agents.", ["Autonomous Agent"], "MIT", True, "Yohei Nakajima", "Open-Source", "yoheinakajima/babyagi", ["pinecone"], ["langchain"], ["langgraph", "crewai", "smolagents"]),
    ("gpt-engineer", "GPT-Engineer", "Early CLI tool that generates an entire codebase from a single prompt (superseded by Lovable).", ["AI Coding", "Autonomous Agent"], "MIT", True, "Anton Osika", "Open-Source", "gpt-engineer-org/gpt-engineer", ["langchain"], [], ["aider", "openhands", "cline"]),
    ("agentgpt", "AgentGPT", "Browser-based autonomous AI agent runner from the 2023 AutoGPT wave.", ["Autonomous Agent"], "GPL-3.0", True, "Reworkd", "Open-Source", "reworkd/AgentGPT", ["langchain"], [], ["dify", "crewai", "langgraph"]),
    ("superagi", "SuperAGI", "Early dev-first open-source autonomous AI agent framework with stagnant maintenance.", ["Autonomous Agent", "Agent Orchestration"], "MIT", True, "TransformerOptimus", "Open-Source", "TransformerOptimus/SuperAGI", ["pinecone", "postgresql"], [], ["langgraph", "crewai", "dify"]),
    ("embedchain", "Embedchain", "Early RAG wrapper framework later pivoted and merged into Mem0.", ["RAG"], "Apache-2.0", True, "Mem0", "Open-Source", "embedchain/embedchain", ["chromadb", "langchain"], [], ["llamaindex", "haystack", "lightrag"]),
    ("localgpt", "LocalGPT", "Early private document chat script using local models and ChromaDB.", ["RAG", "Local AI UI"], "MIT", True, "PromtEngineer", "Open-Source", "PromtEngineer/localGPT", ["langchain", "chromadb"], [], ["anythingllm", "open-webui"]),
    ("gpt4all-legacy", "GPT4All", "Local LLM desktop and Python ecosystem largely eclipsed by Ollama and llama.cpp.", ["Local Inference", "Local AI UI"], "MIT", True, "Nomic AI", "Corporate", "nomic-ai/gpt4all", ["llama-cpp"], ["langchain"], ["ollama", "jan", "open-webui"]),
    ("semantic-kernel-v0", "Guidance (Legacy)", "Constrained generation language with slower ecosystem adoption compared to Outlines/Instructor.", ["Structured Output"], "MIT", True, "Guidance AI", "Open-Source", "guidance-ai/guidance", ["transformers"], [], ["outlines", "instructor", "pydantic-ai"]),
    ("chatdev", "ChatDev", "Early multi-agent software company simulation framework from 2023.", ["Multi-Agent", "AI Coding"], "Apache-2.0", True, "OpenBMB", "Open-Source", "OpenBMB/ChatDev", [], [], ["openhands", "crewai", "langgraph"]),
    ("metagpt", "MetaGPT", "Multi-agent framework assigning SOP roles to LLMs for software generation.", ["Multi-Agent", "AI Coding"], "MIT", True, "DeepWisdom", "Open-Source", "geekan/MetaGPT", ["pydantic"], [], ["openhands", "crewai", "langgraph"]),
    ("h2ogpt", "h2oGPT", "Early private local document Q&A and LLM fine-tuning suite.", ["RAG", "Local AI UI"], "Apache-2.0", True, "H2O.ai", "Corporate", "h2oai/h2ogpt", ["chromadb", "langchain"], [], ["anythingllm", "open-webui"]),
    ("fastchat", "FastChat", "LMSYS open platform for training and serving Vicuna-era LLMs (superseded by SGLang/vLLM).", ["Model Serving", "LLM Inference"], "Apache-2.0", True, "LMSYS", "Open-Source", "lm-sys/FastChat", ["pytorch", "transformers"], [], ["sglang", "vllm"]),
    ("text-generation-webui", "oobabooga WebUI", "Gradio web UI for local LLMs from the 2023 era, largely replaced by Open WebUI and Ollama.", ["Local AI UI", "Local Inference"], "AGPL-3.0", True, "oobabooga", "Open-Source", "oobabooga/text-generation-webui", ["gradio", "llama-cpp"], [], ["open-webui", "ollama", "jan"]),
    ("kuzu", "KuzuDB", "Embedded property graph database whose GitHub repository was archived.", ["Knowledge Graph"], "MIT", True, "Kuzu", "Open-Source", "kuzudb/kuzu", [], ["llamaindex", "langchain"], ["neo4j", "falkordb"]),
    ("falkordb", "FalkorDB", "Low-latency Redis-based property graph database built for Graph-RAG.", ["Knowledge Graph", "Graph-RAG"], "SSPL-1.0", False, "FalkorDB", "Corporate", "FalkorDB/FalkorDB", [], ["langchain", "llamaindex"], ["neo4j"]),

    # --- 8. RETIRED & SUNSETTING LLM API MODELS (15) ---
    ("gpt-5", "GPT-5 (Retired)", "OpenAI flagship model shut down on Dec 11, 2026; API requests now fail.", ["LLM API", "Foundation Model"], "Proprietary", False, "OpenAI", "Corporate", "", [], ["langchain", "llamaindex", "litellm"], ["gpt-6.2-sol", "claude-sonnet-5-5"]),
    ("gpt-5-mini", "GPT-5 mini (Retired)", "OpenAI compact model shut down on Dec 11, 2026; superseded by GPT-6.1 Terra.", ["LLM API", "Foundation Model"], "Proprietary", False, "OpenAI", "Corporate", "", [], ["langchain", "litellm"], ["gpt-6.1-terra"]),
    ("gpt-5-nano", "GPT-5 nano (Retired)", "OpenAI ultra-lightweight model shut down on Dec 11, 2026; superseded by GPT-6 Luna.", ["LLM API", "Foundation Model"], "Proprietary", False, "OpenAI", "Corporate", "", [], ["litellm"], ["gpt-6-luna"]),
    ("gpt-5-pro", "GPT-5 Pro (Retired)", "OpenAI high-compute reasoning variant shut down on Dec 11, 2026.", ["LLM API", "Reasoning"], "Proprietary", False, "OpenAI", "Corporate", "", [], ["litellm"], ["gpt-6.2-sol"]),
    ("o3", "OpenAI o3 (Retired)", "OpenAI reasoning model shut down on Dec 11, 2026; superseded by GPT-6.1/6.2 Sol.", ["LLM API", "Reasoning"], "Proprietary", False, "OpenAI", "Corporate", "", [], ["langchain", "litellm"], ["gpt-6.2-sol"]),
    ("o3-pro", "OpenAI o3-pro (Retired)", "OpenAI extended reasoning model shut down on Dec 11, 2026.", ["LLM API", "Reasoning"], "Proprietary", False, "OpenAI", "Corporate", "", [], ["litellm"], ["gpt-6.2-sol"]),
    ("gpt-image-1.5", "GPT Image 1.5 (Retired)", "OpenAI image generation model shut down on Dec 1, 2026; replaced by GPT Image 2.6.", ["Image Generation", "LLM API"], "Proprietary", False, "OpenAI", "Corporate", "", [], ["langchain"], ["gpt-image-2.6"]),
    ("gpt-image-1-mini", "GPT Image 1 mini (Retired)", "OpenAI lightweight image model shut down on Dec 1, 2026; replaced by GPT Image 2.6.", ["Image Generation", "LLM API"], "Proprietary", False, "OpenAI", "Corporate", "", [], [], ["gpt-image-2.6"]),
    ("gpt-4o-2024-08-06", "GPT-4o (Sunsetting)", "Legacy OpenAI multimodal snapshot scheduled for full shutdown on Jan 14, 2027.", ["LLM API", "Foundation Model"], "Proprietary", False, "OpenAI", "Corporate", "", [], ["langchain", "llamaindex", "litellm"], ["gpt-6-luna"]),
    ("gpt-4.1", "GPT-4.1 (Sunsetting)", "OpenAI dated 2025 API model scheduled for full shutdown on Jan 14, 2027.", ["LLM API", "Foundation Model"], "Proprietary", False, "OpenAI", "Corporate", "", [], ["langchain", "litellm"], ["gpt-6-luna"]),
    ("gpt-4o-mini-tts", "GPT-4o mini TTS (Sunsetting)", "OpenAI text-to-speech model scheduled for shutdown on Jan 6, 2027; replaced by GPT Realtime 2.1 mini.", ["Audio", "LLM API"], "Proprietary", False, "OpenAI", "Corporate", "", [], [], ["gpt-realtime-2.1-mini"]),
    ("claude-sonnet-4-5", "Claude Sonnet 4.5 (Retired)", "Anthropic model retired on Nov 30, 2026; API calls fail unless migrated to Claude Sonnet 5.5.", ["LLM API", "Foundation Model"], "Proprietary", False, "Anthropic", "Corporate", "", [], ["langchain", "llamaindex", "litellm"], ["claude-sonnet-5-5"]),
    ("claude-opus-4-5", "Claude Opus 4.5 (Sunsetting)", "Anthropic flagship model scheduled for retirement on Jan 22, 2027; replaced by Claude Opus 5.5.", ["LLM API", "Foundation Model"], "Proprietary", False, "Anthropic", "Corporate", "", [], ["langchain", "litellm"], ["claude-opus-5-5"]),
    ("gemini-2.5-pro", "Gemini 2.5 Pro (Rerouted)", "Google Gemini model deprecated and rerouted on Dec 1, 2026 to newer Gemini 3.8 Flash endpoints.", ["LLM API", "Foundation Model"], "Proprietary", False, "Google", "Corporate", "", [], ["langchain", "llamaindex", "litellm"], ["gemini-3.8-flash"]),
    ("gemini-2.5-flash", "Gemini 2.5 Flash (Rerouted)", "Google Gemini model deprecated and rerouted on Dec 1, 2026 to Gemini 3.5 Flash-Lite.", ["LLM API", "Foundation Model"], "Proprietary", False, "Google", "Corporate", "", [], ["langchain", "litellm"], ["gemini-3.5-flash-lite"]),

    # --- 9. ACTIVE SUCCESSOR LLM API MODELS (9) ---
    ("gpt-6.2-sol", "GPT-6.2 Sol", "OpenAI current flagship reasoning and multimodal API model replacing GPT-5 and o3.", ["LLM API", "Foundation Model", "Reasoning"], "Proprietary", False, "OpenAI", "Corporate", "", [], ["langchain", "llamaindex", "litellm"], ["claude-sonnet-5-5", "gemini-3.8-flash"]),
    ("gpt-6.1-terra", "GPT-6.1 Terra", "OpenAI fast cost-efficient general-purpose API model replacing GPT-5 mini.", ["LLM API", "Foundation Model"], "Proprietary", False, "OpenAI", "Corporate", "", [], ["langchain", "litellm"], ["gemini-3.5-flash-lite"]),
    ("gpt-6-luna", "GPT-6 Luna", "OpenAI ultra-lightweight low-latency API model replacing GPT-5 nano, GPT-4o, and GPT-4.1.", ["LLM API", "Foundation Model"], "Proprietary", False, "OpenAI", "Corporate", "", [], ["langchain", "llamaindex", "litellm"], ["gemini-3.5-flash-lite"]),
    ("gpt-image-2.6", "GPT Image 2.6", "OpenAI current image generation API model replacing GPT Image 1.5 and 1 mini.", ["Image Generation", "LLM API"], "Proprietary", False, "OpenAI", "Corporate", "", [], ["langchain"], []),
    ("gpt-realtime-2.1-mini", "GPT Realtime 2.1 mini", "OpenAI low-latency speech and audio API model replacing GPT-4o mini TTS.", ["Audio", "LLM API"], "Proprietary", False, "OpenAI", "Corporate", "", [], [], []),
    ("claude-sonnet-5-5", "Claude Sonnet 5.5", "Anthropic current balanced coding and reasoning API model replacing Claude Sonnet 4.5.", ["LLM API", "Foundation Model", "AI Coding"], "Proprietary", False, "Anthropic", "Corporate", "", [], ["langchain", "llamaindex", "litellm"], ["gpt-6.2-sol", "gemini-3.8-flash"]),
    ("claude-opus-5-5", "Claude Opus 5.5", "Anthropic current frontier flagship API model replacing Claude Opus 4.5.", ["LLM API", "Foundation Model", "Reasoning"], "Proprietary", False, "Anthropic", "Corporate", "", [], ["langchain", "litellm"], ["gpt-6.2-sol"]),
    ("gemini-3.8-flash", "Gemini 3.8 Flash", "Google high-speed multimodal reasoning API model replacing Gemini 2.5 Pro.", ["LLM API", "Foundation Model"], "Proprietary", False, "Google", "Corporate", "", [], ["langchain", "llamaindex", "litellm"], ["gpt-6.2-sol", "claude-sonnet-5-5"]),
    ("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite", "Google ultra-fast low-cost API model replacing Gemini 2.5 Flash.", ["LLM API", "Foundation Model"], "Proprietary", False, "Google", "Corporate", "", [], ["langchain", "litellm"], ["gpt-6-luna"]),
]

RETIRED_DATES = {
    "gpt-5": "2026-12-11T00:00:00Z",
    "gpt-5-mini": "2026-12-11T00:00:00Z",
    "gpt-5-nano": "2026-12-11T00:00:00Z",
    "gpt-5-pro": "2026-12-11T00:00:00Z",
    "o3": "2026-12-11T00:00:00Z",
    "o3-pro": "2026-12-11T00:00:00Z",
    "gpt-image-1.5": "2026-12-01T00:00:00Z",
    "gpt-image-1-mini": "2026-12-01T00:00:00Z",
    "gpt-4o-2024-08-06": "2027-01-14T00:00:00Z",
    "gpt-4.1": "2027-01-14T00:00:00Z",
    "gpt-4o-mini-tts": "2027-01-06T00:00:00Z",
    "claude-sonnet-4-5": "2026-11-30T00:00:00Z",
    "claude-opus-4-5": "2027-01-22T00:00:00Z",
    "gemini-2.5-pro": "2026-12-01T00:00:00Z",
    "gemini-2.5-flash": "2026-12-01T00:00:00Z",
}

tools = []
for row in RAW_TOOLS:
    entry = {
        "tool_id": row[0],
        "name": row[1],
        "description": row[2],
        "tasks": row[3],
        "license": row[4],
        "is_open_source": row[5],
        "developer": row[6],
        "developer_type": row[7],
        "github_repo": row[8],
        "depends_on": row[9],
        "integrates_with": row[10],
        "alternatives": row[11],
    }
    if row[0] in RETIRED_DATES:
        entry["last_commit_date"] = RETIRED_DATES[row[0]]
        entry["stars"] = 0
        entry["is_deprecated"] = True
    tools.append(entry)

with open("data/tools_raw.json", "w", encoding="utf-8") as f:
    json.dump(tools, f, indent=2)

print(f"[OK] Generated data/tools_raw.json with {len(tools)} tools.")