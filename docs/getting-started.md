# Get started

There are three ways to run Docling Studio:

| Way | Use it to | You need |
|-----|-----------|----------|
| [Docker image](#run-the-docker-image) | Try it, or install it on one server | Docker |
| [Docker Compose](#run-with-docker-compose) | Build it from this repository | Docker and a clone of the repo |
| From source | Work on the code | See [Contributing](https://github.com/scub-france/Docling-Studio/blob/main/CONTRIBUTING.md) |

## Run the Docker image

```bash
docker run -p 127.0.0.1:3000:3000 ghcr.io/scub-france/docling-studio:latest-local
```

Open <http://localhost:3000>. The [user guide](user-guide.md) walks you through the screens.

This image runs Docling inside the container, on CPU. No GPU is needed, and it works on Intel and ARM machines (Apple Silicon included). Give Docker at least 6 GB of memory; 8 GB is better.

The first analysis is slower than the next ones: Docling downloads its models from HuggingFace at that moment.

Keep port 3000 private: the [MCP server](mcp-server.md) is on by default and has no authentication.

### Keep your data

Without volumes, your documents and analyses are lost when the container is removed. Mount two volumes to keep them:

```bash
docker run -p 127.0.0.1:3000:3000 -v docling-data:/app/data -v docling-uploads:/app/uploads ghcr.io/scub-france/docling-studio:latest-local
```

### Image tags

| Tag | What you get |
|-----|--------------|
| `latest-local` | Latest release. Docling runs in the container. Includes Ask. |
| `latest-remote` | Latest release, much smaller. Docling runs on a [Docling Serve](https://github.com/docling-project/docling-serve) server you provide. No Ask. |
| `X.Y.Z-local`, `X.Y-local` | A fixed version (for example `0.7.2-local`), or the latest patch of a minor version. Same with `-remote`. |

To use the remote image, point it at your Docling Serve server:

```bash
docker run -p 127.0.0.1:3000:3000 -e DOCLING_SERVE_URL=http://my-docling-serve:5001 ghcr.io/scub-france/docling-studio:latest-remote
```

Add `-e DOCLING_SERVE_API_KEY=...` if the server needs a key.

## Run with Docker Compose

This builds the app from the repository.

```bash
git clone https://github.com/scub-france/Docling-Studio.git
cd Docling-Studio
docker compose up --build
```

Open <http://localhost:3000>. Two containers run:

```mermaid
flowchart LR
    subgraph Compose ["Docker Compose"]
        Frontend("frontend<br/>nginx") -->|/api| Parser("document-parser<br/>FastAPI + Docling")
        Parser --> Data[("SQLite<br/>+ uploaded PDFs")]
    end
    Browser(["Browser"]) -->|port 3000| Frontend

    classDef grey fill:#607D8B1F,stroke:#607D8B,stroke-width:1.5px
    classDef orange fill:#FF57221F,stroke:#FF5722,stroke-width:2px
    classDef teal fill:#0096881F,stroke:#009688,stroke-width:1.5px
    class Browser grey
    class Frontend,Parser orange
    class Data teal
    style Compose fill:#FF57220A,stroke:#FF572266,stroke-width:1px,stroke-dasharray:4 4
```

The first analysis is slow: Docling downloads its models from HuggingFace at that moment.

To use Docling Serve instead of running Docling in the backend:

```bash
CONVERSION_MODE=remote docker compose --profile remote up --build
```

OpenSearch and Neo4j serve ingestion, which is deprecated and goes away in 0.8.0. If you still need them, see [Configuration](configuration.md#ingestion-deprecated).

## Enable Ask

Ask answers questions about a document, on your machine. It is hidden by default: start the backend with `ASK_MODE=visible` to show it.

It works at two levels:

- **Without a model**, Ask finds the sections that speak of the question and shows them on the page. Nothing else to install: this is what you get with `ASK_MODE=visible` alone.
- **With a local model**, it also writes an answer, each fact with its exact words highlighted on the page. This needs [Ollama](https://ollama.com) running on your machine with a model downloaded, for example `ollama pull granite4.1:3b`, and the model switched on in Studio.

The sections are ranked by a small model, [`ibm-granite/granite-embedding-reranker-english-r2`](https://huggingface.co/ibm-granite/granite-embedding-reranker-english-r2) (about 600 MB), downloaded from Hugging Face on the first question. It runs in the `local` image; the `remote` image has no `torch` and ranks by the words of the question instead. `ASK_RANKER` chooses: see [Configuration](configuration.md).

Inside a container, `localhost` is the container itself. Use `http://host.docker.internal:11434` to reach Ollama on your machine. That works as is with Docker Desktop (macOS, Windows). On Linux, two more steps:

- start Ollama with `OLLAMA_HOST=0.0.0.0`, so it accepts connections from containers;
- add `--add-host=host.docker.internal:host-gateway` to `docker run`. With Compose, put `extra_hosts: ["host.docker.internal:host-gateway"]` under `document-parser` in a `docker-compose.override.yml`.

With the Docker image, set everything at start:

```bash
docker run -p 127.0.0.1:3000:3000 -e ASK_MODE=visible -e REASONING_ENABLED=true -e OLLAMA_HOST=http://host.docker.internal:11434 -e REASONING_MODEL_ID=granite4.1:3b ghcr.io/scub-france/docling-studio:latest-local
```

With Docker Compose:

```bash
ASK_MODE=visible docker compose up --build
```

The compose files do not pass the model variables to the backend, so set the model in the app:

1. Open **Settings**, section **Ask**, and set **Answer model** to **Enabled**.
2. Click the **Ollama** logo. Set **Ollama address** to `http://host.docker.internal:11434` and click **Test connection** (**Retry** once it has failed).
3. Choose a model Ollama lists, or **Download** a recommended one, then click **Use for Ask**. It saves. When Ollama is already the one in use, click **Save** instead.

The **Ask** button then shows in the header of result pages. What you save in Settings is stored in the app database and takes priority over the environment variables. **Reset to environment** removes it. See [Answering with a local model](configuration.md#answering-with-a-local-model).

## Upgrade

Your documents and analyses live in the SQLite file that `DB_PATH` points to (`/app/data/docling_studio.db` in the images) and in the upload folder. A new version may change the database when it starts. To upgrade, stop the container, back up that file, then start the new image on the same volumes.

With the volumes from [Keep your data](#keep-your-data), this copies the database to the current folder:

```bash
docker run --rm -v docling-data:/data -v "$PWD":/backup alpine cp /data/docling_studio.db /backup/
```

### From 0.7.4 to 0.7.5

The first start of 0.7.5 upgrades a 0.7.4 database in place, and 0.7.4 no longer starts on the upgraded file. Nothing needs to be analyzed again.

1. **Back up the database file first**, as above. Restoring it is the only way back to 0.7.4: see the [rollback playbook](release/rollback-playbook.md).
2. **Start 0.7.5 on the same volumes.** The backend adds the tables and columns it needs, renames `document_analysis_state.active_analysis_id` to `current_analysis_id`, and moves the Ask settings saved in **Settings** from `reasoning` to `ask`. The logs show a line starting with `Upgraded database:` for each step.
3. **Update scripts that call the Ask settings API.** `/api/config/reasoning` becomes `/api/config/ask`, and its `/test`, `/test-key` and `/pull` routes move with it. In the bodies, `ollamaModel` replaces `modelId`. `maxIterations`, `providerType` and `diagnostics.depsPresent` are gone, and `/api/health` no longer gives `reasoningAvailable`: read `askLevel`. `POST /api/documents/{id}/reasoning` answers `410 Gone`.
4. **Clean the environment.** `LLM_PROVIDER_TYPE` and `REASONING_MAX_ITERATIONS` are no longer read: remove them. The other variables keep their names, `REASONING_ENABLED`, `OLLAMA_HOST` and `REASONING_MODEL_ID` included.
5. **If Studio is reached from other machines**, open it again: it now listens on `127.0.0.1` by default. Set `STUDIO_BIND_ADDRESS=0.0.0.0` with compose, or `-p 3000:3000` with `docker run`, and set `ADMIN_TOKEN`. See [Opening Studio to other machines](configuration.md#opening-studio-to-other-machines).
6. **The stores need the admin token** when the server has one: scripts that create, change or delete a store, remove a document from it or test its connection send `X-Admin-Token`. On a Hugging Face Space, the stores are read-only.

The full list is in the BREAKING CHANGES of [`CHANGELOG.md`](https://github.com/scub-france/Docling-Studio/blob/main/CHANGELOG.md).

### From 0.7.3 to 0.7.4

The first start of 0.7.4 upgrades a 0.7.3 database in place. Nothing needs to be analyzed again. The backend:

- creates the tables the new version needs, among them those of the [analysis editor](analysis-editor.md);
- adds two columns to `document_versions`;
- gives each document with a completed analysis an active analysis: the latest completed one, preferring one that kept its Docling document.

Each step is skipped when already done, so the next starts change nothing. The logs show a line starting with `Upgraded database:` for each column added and for the active analyses chosen. The 0.7.3 table `chunk_edits` stays in the file, unused.

Going back to 0.7.3 on an upgraded database is not supported or tested. To go back, restore the backup you made before the upgrade. Work done in 0.7.4 since then, edits included, is lost.

A database created before 0.6.1 is not upgraded: delete the file and start again.

## Next

- [User guide](user-guide.md): the screens, step by step.
- [Configuration](configuration.md): the settings and the optional services.
- [Troubleshooting](troubleshooting.md): when something does not work.
