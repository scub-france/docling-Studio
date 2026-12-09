# Troubleshooting

## The Ask button does not show up

The **Ask** button is only on result pages (**Documents**, then a row), in the header. It opens Ask in a panel on the right.

Ask is hidden unless the backend runs with `ASK_MODE=visible`. Hidden, there is no Ask button and no section for its model in **Settings** either.

## Ask finds sections but writes no answer

No model is set: Ask then stops at the sections. Open **Settings**, the section about the model of Ask:

- **Status** is **Disabled**: set it to **Enabled**, give the Ollama URL and a model, and click **Save**.
- `LLM_PROVIDER_TYPE` set to anything but `ollama` also keeps the model off.

The environment variables only give the starting values. After a **Save** in Settings, the values come from the database, and changing `REASONING_ENABLED` has no effect until you click **Reset to environment**.

## Ask opens the wrong sections

- The model that ranks sections is an English one. On a document in another language, unfold **Sections** in the answer and use **Also read** on the right one, or select a block of the right section before asking.
- The log line `Section ranker … could not be loaded; ranking by words instead` means the ranking model is missing (no `torch`, or no access to `huggingface.co` on the first question). Ask then ranks by the words the question shares with each section, which misses synonyms.

## The answer takes a long time to start

A reasoning model (`qwen3`, `deepseek-r1`…) thinks before it writes, and Studio waits for the end of the thinking. A model that does not reason, such as `granite4.1:3b`, starts within seconds.

## Ask fails, or Test connection says "Host unreachable"

- Check that Ollama is running and that the model is pulled: `ollama list`.
- In a container, `localhost` is the container itself. Use `http://host.docker.internal:11434` as the Ollama URL. On Linux, Ollama must listen on all interfaces and the container needs the `host-gateway` mapping: see [Enable Ask](getting-started.md#enable-ask).

## The first analysis takes minutes

Docling downloads its models from HuggingFace during the first analysis, with the published image too. Wait for it: the next analyses reuse them until the container is recreated. The server needs access to `huggingface.co` for this.

## "File too large"

The file is over `MAX_FILE_SIZE_MB` (50 MB by default). Raise it, and keep `NGINX_MAX_BODY_SIZE` above it. See [Limits](configuration.md#limits).

## "429 Too Many Requests"

More than `RATE_LIMIT_RPM` requests in a minute (100 by default). Behind the bundled nginx, all users share this one limit. Raise it, or set `0` to turn it off.

## The API answers 421 "Invalid Host header"

The name in the address bar is not in `API_ALLOWED_HOSTS`, which accepts only `localhost`, `127.0.0.1` and `[::1]` by default. Add that name, without the port, or the name your proxy forwards in `Host`: `API_ALLOWED_HOSTS=studio.lan`. An entry that is not a bare host name, such as a name with a port, a URL or a wildcard pattern, is ignored: the start-up log names it. See [Host check on the API](configuration.md#host-check-on-the-api).

## Large PDFs take long to show behind a proxy

The viewer loads the PDF in parts, with HTTP `Range` requests. A proxy that drops them makes the browser download the whole file before the first page shows. Let `Range` requests and their `206` answers through: see [Behind your own proxy](configuration.md#behind-your-own-proxy).

## My documents are gone

`docker run` keeps the data inside the container: a restart keeps it, but removing the container or starting a new one from the image loses it. Mount volumes for `/app/data` and `/app/uploads`: see [Keep your data](getting-started.md#keep-your-data).

## The server does not start

Read the first error in the logs (`docker logs <container>` or `docker compose logs document-parser`):

- **`ValueError`**: a setting has an invalid value. The message usually names it. `invalid literal for int()` means a number setting got text. See [Configuration](configuration.md).
- **`STORE_SECRET_KEY is required`**: a store in the database has an encrypted password, and `STORE_SECRET_KEY` is not set. Set it back to the key used before. A new key cannot read the old passwords.

## `docker pull` from ghcr.io says "denied"

The images are public. This error usually comes from an old ghcr.io login saved on your machine. Run `docker logout ghcr.io` and pull again.

## The interface is in French

That is the default. Open **Paramètres** and set **Langue** to **EN**.

## Where is the API documentation (Swagger)?

It is served by the backend at `/docs`, which is not reachable through port 3000. Run the backend from source (see [Contributing](https://github.com/scub-france/Docling-Studio/blob/main/CONTRIBUTING.md)) and open <http://localhost:8000/docs>.
