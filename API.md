# API and dashboard

**The API** is a FastAPI application in `src/api/`. It is the gateway to the database: the skills and the dashboard ask the API and hold no SQL of their own.

- **All routes**, with their file and the key they ask for: [docs/reference/api.md](docs/reference/api.md). The page is generated from the code.
- **Try them** in your browser while Aria runs: `http://localhost:5050/api/docs`.
- **Tables:** [docs/reference/data-model.md](docs/reference/data-model.md), also generated.
- **GraphQL** is at `/graphql`; its code is in `src/api/gql/`.

**Keys.** Most routes need the header `X-API-Key`. Your settings file holds two keys: `ARIA_API_KEY` for normal use and `ARIA_ADMIN_KEY` for administration. With no key set, the API answers 503 and stays closed. `/health` needs no key.

**Answers you may meet**

| Answer | What it means |
|---|---|
| 409 from a chat | She is still answering, or work she handed on is not finished. Try again later |
| 403 on a roundtable, a swarm or a message | The request came from a private chat, which may not do this |
| 429 | Too many requests in a short time |
| 503 | A key or a service is missing. The text says which |

**Files in a chat.** At most 5 files in a message, 10 MB each and 20 MB together; a PDF may have 50 pages. A file belongs to its chat and is deleted with it.

**The database schema.** There is no folder of migrations. When the API starts, `ensure_schema()` in `src/api/db/session.py` adds what is missing. Each step runs once. `/health/db` shows if a step failed.

**The dashboard** is a Flask application in `src/web/`. It draws what the API answers and passes the browser's requests on, with the key added. So the key is not in your browser, but everybody who can open the dashboard can use it: [SECURITY.md](SECURITY.md). Its menu is one list, `NAVIGATION` in `src/web/app.py`.

**Other programs** can work with Aria under their own key: [docs/external-actor-contract.md](docs/external-actor-contract.md).
