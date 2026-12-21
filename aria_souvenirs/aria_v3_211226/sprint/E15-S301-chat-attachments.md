# E15-S301: Text, image and PDF attachments with preview and explicit Send
**Epic:** E15 - Chat workspace | **Priority:** P2 | **Points:** 8 | **Phase:** 3
**Status:** Integrated in isolation; full-candidate validation, PostgreSQL concurrency, native OCR and Compose acceptance remain required.

## Implementation progress

The approved scope includes local OCR for scanned PDFs and the following defaults:
10 MiB/file, 20 MiB/send, five files/send, 20 MP/image, 50 pages/PDF,
100,000 extracted characters/send, one-hour orphan expiry and a 15-minute
startup/periodic sweep. The catalog now holds these values.

The local parser validates UTF-8 text, decoded PNG/JPEG/WebP, and PDF page
counts, extracts PDF text and invokes the local Tesseract executable for pages
without text or with embedded images. It reports incomplete or unavailable extraction.
The authenticated upload runs in a bounded subprocess without model or external parser calls.
The composer previews and removes files before explicit Send; image inputs require a
catalog-compatible model and the gateway does not silently rotate models. Retry
uses the original message ID for the same draft. Slash commands must be sent separately.

Originals and extracted text live under `aria_memories/.chat_attachments`, keyed
by generated IDs. Private-session end deletes them after transaction commit;
the startup/periodic sweep removes expired staged files and files whose live and
archive sessions have both gone. Archive references retain their files.
History links use the session-bound access route. JSONL/Markdown export contains
attachment metadata, not copies of file contents; attachment-bearing exports
are returned to the caller but not saved as separate long-lived files.

The API requirements add Pillow (wheel metadata: MIT-CMU) and pypdfium2
(BSD-3-Clause / Apache-2.0, with bundled dependency licences); the container
adds Tesseract and its English language data (Apache-2.0). Their upstream
licences are available at [Pillow](https://github.com/python-pillow/Pillow/blob/main/LICENSE),
[pypdfium2](https://github.com/pypdfium2-team/pypdfium2/tree/main/LICENSES),
[PDFium and bundled components](https://github.com/pypdfium2-team/pypdfium2/blob/main/BUILD_LICENSES/pdfium.txt),
[Tesseract](https://github.com/tesseract-ocr/tesseract/blob/main/LICENSE), and
[language data](https://github.com/tesseract-ocr/tessdata/blob/main/LICENSE).
Redistributors must preserve the applicable bundled notices.

Focused Python 3.14 and 3.13 tests exercise image/PDF parsing, a fake local OCR
boundary, authenticated uploads, real filesystem cleanup, gateway stream and
non-stream payloads, and browser preview/send/retry behavior. Tesseract is
absent from the host test environment: actual OCR and container acceptance
remain unverified. No Compose or production container was run. On Linux the
worker also has an address-space limit; macOS supplies CPU and wall-clock limits.
Real PostgreSQL concurrency was not exercised. Integration reproduced SQLAlchemy
emitting `FOR NO KEY UPDATE`, which can block a turn's own session-update tool.
Both turn paths now compile to `FOR KEY SHARE`: private deletion remains
serialized, while ordinary non-key updates are not blocked by that explicit
lock. Nonblocking, transaction-scoped PostgreSQL advisory claims prevent
concurrent binding of the same upload without exclusively locking session
updates. Compiled-SQL and busy-claim regressions pass; actual PostgreSQL
interleaving remains a runtime gate.

An isolated source fix at `180d560d94cd046a196b4d24fec5d29aab2dfe26` preserves
attachment-session HTTP 400, 403 and 404 responses, including their details and
headers, rather than converting them to server errors. Direct and wrapped
allowance refusals remain HTTP 429 in focused tests. The coordinator independently
reported 69 related tests passing on that commit. This is not a full-suite,
PostgreSQL or deployment acceptance.

The parser defaults to one subprocess per API worker, with a 512 MiB Linux
address-space limit, 150 CPU seconds and a 180-second wall-clock deadline. This
leaves headroom within the existing API container's default memory budget;
additional API workers require a corresponding capacity review. These technical
limits do not change the owner-approved file/page/pixel/send limits.

Five long-named image previews originally produced a 1624px tray on an 844px
phone viewport. The tray now scrolls within a bounded viewport fraction, keeping
the composer reachable. Invalid preview/capability responses fail explicitly,
and failed draft deletion is logged for orphan cleanup rather than suppressed.

## What this changes for Aria

The operator can attach text, images and PDFs, preview/remove them,
and choose when to send. Images use a catalog-declared compatible model through
LiteLLM; PDFs show whether extracted text is complete, partial, or absent.
Aria's repository remains read-only. Nothing gives her arbitrary filesystem
access, changes her soul, or takes away existing tools.

## Original problem (historical)

The operator explicitly requested image/PDF support as well as text attachments.
`src/web/templates/engine_chat.html:1215-1244` has no file input or preview.
`src/api/routers/engine_chat.py:71-75` defines message content as a string.
`aria_engine/streaming.py:441-490,520` accepts a textual message into the existing
turn path. There is no upload route in the inspected API routers.
`src/api/routers/models_config.py:169-176` already derives `vision` from catalog
input types; a model icon alone is not an implemented multimodal send path.

## Original root cause

This is a missing end-to-end capability, not a styling fix. Adding a file input
would be misleading: bytes must cross the web proxy, API validation, storage or
in-memory transport, turn preparation, provider request and historical rendering.
The persistence/export/private-session paths also need an attachment contract.
None of these can safely be inferred from `vision: true`.

## Fix

The following is the historical proposed insertion point. The implementation
uses a standalone attachment module and integrates it with the shared composer.

`src/web/templates/engine_chat.html:1218-1220`, proposed additive entry point:

BEFORE:
```html
                <textarea id="chatInput" aria-label="Message to Aria" class="chat-input" placeholder="Send a message to Aria…"
                          rows="1" autofocus></textarea>
```
AFTER, only once a working transport is integrated:
```html
                <button id="chatAttachButton" type="button" class="page-btn" disabled>Attach files</button>
                <input id="chatFiles" type="file" multiple
                       accept="text/plain,text/markdown,text/csv,application/json,application/pdf,image/png,image/jpeg,image/webp"
                       aria-label="Attach text, images or PDFs" hidden>
                <textarea id="chatInput" aria-label="Message to Aria" class="chat-input" placeholder="Send a message to Aria…"
                          rows="1" autofocus></textarea>
```

### Original design checklist (historical)

1. Trace the actual gateway message type and LiteLLM image support using local
   fake-provider requests. Inspect the catalog instead of naming a model.
2. Choose a commercially usable open-source PDF/image parser already present if
   one exists. If none exists, verify licence, resource bounds and lockfile impact
   before adding a dependency. Do not silently call an external parser/OCR service.
3. Specify authenticated bounded uploads, byte-signature/type checks, file/page/
   pixel limits, safe generated IDs and original-name-as-data handling. Put
   tunables in the existing configuration/catalog owner and return capabilities
   to the UI; do not copy limits into frontend constants.
4. Store temporary content only under `aria_memories/`. Proposed retention:
   unreferenced uploads expire after one hour; a cleanup task runs every
   fifteen minutes and on startup. Referenced content is removed with its
   owning session's final purge, including archived-session cleanup. Private
   content is removed at private-session end. These periods are PROPOSED
   and must become catalog values before implementation.
5. Images: no compatible model -> explicit explanation; preserve the draft and
   offer catalog choices, never silently change the operator's model.
6. PDFs: extracted-text preview with page count, truncation and extraction
   failures; scanned PDFs must say OCR is unavailable unless a verified local
   OCR path is actually installed. Encrypted/unreadable PDFs fail explicitly.
7. Define reload/export/deletion behavior, race cancellation, duplicate Send
   handling and whether derived thumbnails/text share the original's lifetime.
8. Produce full verified exact before/after diffs for every affected file,
   concrete CI tests and the cleanup owner, then regrade this ticket AA+.
   Split storage/transport and UI into dependent tickets if their contexts grow.

## Acceptance criteria

- Text, PNG/JPEG/WebP and text-based PDFs can be previewed, removed and sent.
- Selecting a file makes zero model calls and shares no file with a third-party
  parser. Send clearly discloses that provider-bound content leaves the host.
- Unsupported/binary/oversized/corrupt/encrypted input fails visibly without
  losing the draft; MIME labels and filenames alone are not trusted.
- Model compatibility follows the catalog and existing gateway only.
- An image containing text is not claimed to have been read by a text-only model.
- Pending files do not leak into a new session or survive private-session end.
- Cleanup is clock-controlled and tested for originals and every derived file.

## Constraints

| # | Constraint | Applies | Notes |
|---|-----------|---------|-------|
| 0 | Aria stays autonomous | ✅ | Additive operator input; no new work veto or removed tool. |
| 1 | 5-layer architecture | ✅ | API owns storage/ORM; skills use api_client, not direct DB. |
| 2 | Secrets in .env | ✅ | No .env access; no credentials in URLs/logs or attachment metadata. |
| 3 | models.yaml source | ✅ | Derive input modes from catalog; no model-name constants. |
| 4 | Docker-first testing | Pending | Native OCR, PostgreSQL concurrency and local Compose acceptance remain required; no deployment is authorized. |
| 5 | aria_memories writable path | ✅ | All upload and derivative writes confined there. |
| 6 | No soul modification | ✅ | No identity changes. |
| 7 | Free/open dependencies | ✅ | Pillow, PDFium/pypdfium2 and Tesseract notices/licences are listed above; preserve bundled notices when redistributing. |
| 8 | Modular, one source | ✅ | One capability/limits contract, separate attachment module. |
| 9 | Retention and cleanup | ✅ | Catalog-owned one-hour orphan TTL and fifteen-minute/startup sweep; session/private purge owns originals and extracted metadata/text. Archive references retain files until final session removal. |
| 10 | LiteLLM gateway | ✅ | No direct provider calls or external OCR/parser service. |

## Dependencies

E15-S297/E15-S299 session-race and readonly behavior must be integrated first. Reuse
E15-S300's context tray if accepted; do not duplicate draft state. Existing
S-176 private-session semantics and S-178 retention work must be checked against
actual code, not assumed complete from the historical board.

## Verification

Focused validation (run with isolated test dependencies, no live provider):
```bash
python -m pytest tests/unit/test_chat_attachment_parser.py tests/unit/test_chat_attachment_routes.py \
  tests/unit/test_chat_attachment_storage.py tests/unit/test_chat_attachments_browser.py \
  tests/unit/test_private_session.py tests/unit/test_llm_gateway_fallback.py \
  tests/unit/test_llm_gateway_route.py tests/test_streaming_activity.py -q
```
The filesystem tests check actual deletion after expiration and private commit;
the browser and provider use local fakes. A real scanned-PDF OCR smoke and the
required Compose/runtime gate are still outstanding.

## Original prompt for Agent (historical; owner approval supersedes the design gate)

1. This is a DESIGN task first. Do not ship an inert file picker. Read the
   execution/deploy/working-with-Aria modules, the cited composer/send handlers,
   `aria_models/models.yaml`, the gateway types, `aria_engine/private_session.py`,
   `src/api/routers/artifacts.py` and the current cleanup/configuration owners.
2. Work only in a remote-free isolated clone. No production writes, .env access,
   arbitrary repository clones, third-party uploads or soul changes.
3. Finish the eight readiness items above. Use tiny locally generated fixtures
   and fake provider responses. Ask the owner only for unresolved policy choices.
4. Replace this design gate with complete, source-verified AA+ implementation
   tickets, including exact diffs and all constraints 0-10, before implementation.
5. Execute only once that scope is accepted; run type/syntax checks, focused
   browser/API/cleanup tests and required host/locked-version/Compose gates.
6. Report actual results and remaining limits. No deploy without the tagged,
   approved runbook process.
