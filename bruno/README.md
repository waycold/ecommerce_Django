# Ecommerce AI - Bruno API Test Suite

Comprehensive API test suite for the Ecommerce AI platform, migrated from Postman into [Bruno](https://www.usebruno.com/), an open-source, Git-friendly API client and runner.

This suite covers end-to-end testing, integration tests, and security guardrails across both core services:
1. **Django Core Backend**: Internal analytics, inventory health, catalog vector search, CRM RFM insights, safe SQL sandbox, and service-to-service secret enforcement.
2. **AI Agent Gateway (FastAPI)**: Multi-agent routing (Portfolio, Ecommerce, Analytics), real-time SSE streaming, session history persistence, role-based JWT auth (401/403), intent classification, memory isolation, and anti-fabrication guardrails.

---

## Directory Structure

```text
bruno/
├── bruno.json                               # Collection metadata and ignore rules
├── .env.example                             # Template for local environment secrets
├── README.md                                # This documentation
├── environments/
│   ├── Local Development.bru                # Targets local instances (localhost:8000 / localhost:8001)
│   └── Production (Render).bru              # Targets live cloud deployments on Render
├── 01 - Django Core/
│   ├── Analytics/                           # Sales metrics, margin rankings, funnel & abandonment
│   ├── Inventory/                           # Real-time stock health & 30-day runout rates
│   ├── Catalog & Search/                    # Keyword synonym search, pgvector semantic search, reviews
│   ├── Customers/                           # CRM RFM segmentation & Customer Lifetime Value (LTV)
│   ├── SQL Sandbox/                         # Read-only sandboxed SQL query execution
│   └── Security & Defenses/                 # Auth secret rejection (401) & destructive DDL rejection (400)
├── 02 - AI Agent Gateway/
│   ├── Health & Infrastructure/             # Health checks, ping pong, downstream probes, OpenAPI spec
│   ├── Multi-Agent Chat/                    # Portfolio, Ecommerce, Analytics chat & real-time SSE stream
│   ├── Session History/                     # Registered agents, session retrieval, and history clearing
│   └── QA & Guardrails/                     # Token validation (401/403/200), intent routing (EN/ES),
│                                            # memory isolation, anti-fabrication, and schema validation
└── postman_backup/                          # Exact original Postman JSON collection & environment exports
    ├── AI Agent Gateway & Django Core - Complete API Test Suite.postman_collection.json
    ├── AI Database Query Endpoints - Chatbot Emulation Test.postman_collection.json
    ├── Chatbot Engine Gateway — Multi-Agent QA.postman_collection.json
    ├── Chatbot Gateway - Render.postman_environment.json
    └── Ecommerce Django AI Engine Environment.postman_environment.json
```

---

## Opening the Collection in Bruno GUI

1. Install **Bruno** (Desktop App) from [usebruno.com](https://www.usebruno.com/) or via package manager:
   ```bash
   # Windows (winget)
   winget install Bruno.Bruno

   # macOS (Homebrew)
   brew install bruno

   # Linux (snap or deb)
   snap install bruno
   ```
2. Launch Bruno and click **"Open Collection"**.
3. Navigate to and select the `bruno/` directory within this repository (`c:\Users\facur\Documents\ecommerce_Django\bruno`).
4. In the top-right environment dropdown, select either:
   - **Local Development** (when running services locally)
   - **Production (Render)** (when testing live deployment)

---

## Environments & Secrets Configuration

### Environment Variables

| Variable | Description | Local Default | Production (Render) |
| :--- | :--- | :--- | :--- |
| `django_url` | Django Backend root URL | `http://127.0.0.1:8000` | `https://ecommerce-django-fd4t.onrender.com` |
| `gateway_url` | AI Agent Gateway root URL | `http://127.0.0.1:8001` | `https://ai-agent-gateway-sued.onrender.com` |
| `session_id_ecommerce` | Session ID for Ecommerce Agent tests | `sess_local_ecommerce_001` | `sess_qa_ecommerce_001` |
| `session_id_analytics` | Session ID for Analytics Agent tests | `sess_local_analytics_001` | `sess_qa_analytics_001` |
| `session_id_shared` | Session ID for Cross-Agent Memory Isolation tests | `sess_local_shared_001` | `sess_qa_shared_isolation_001` |

### Secret Variables (`vars:secret`)

Secret variables are kept out of version control for security.
The following secrets are defined:

- `internal_secret`: Shared secret for `X-Internal-Secret` microservice authentication between Gateway and Django.
- `staff_token`: JWT of an active Django user with `is_staff=True` (used to test authorized Analytics access).
- `non_staff_token`: JWT of a valid standard user without staff privileges (used to assert `403 Forbidden`).

#### Setting Secrets in Bruno GUI
1. Open the Environment settings (gear icon next to the Environment dropdown).
2. Click on the selected environment (e.g., `Production (Render)`).
3. Fill in the values for the secret variables marked with the lock icon. Bruno encrypts these locally on your machine.

#### Setting Secrets for CLI Execution (`.env`)
You can provide secret values locally via a `.env` file at `bruno/.env` (which is git-ignored):

```bash
cp bruno/.env.example bruno/.env
```

Edit `bruno/.env`:
```env
internal_secret=django-insecure-internal-microservice-secret
staff_token=eyJhbGciOi...
non_staff_token=eyJhbGciOi...
```

---

## Running Tests with Bruno CLI

The Bruno CLI (`@usebruno/cli`) allows running the collection in CI/CD pipelines or from the terminal without opening the desktop app.

### Installation

Run directly with `npx` (requires Node.js):
```bash
npx @usebruno/cli --version
```
Or install globally:
```bash
npm install -g @usebruno/cli
```

### Running Entire Collection

From the `bruno/` directory:

```bash
cd bruno

# Run against Production
npx @usebruno/cli run --env "Production (Render)"

# Run against Local Development
npx @usebruno/cli run --env "Local Development"
```

### Running a Specific Sub-Folder

You can execute a single category or feature area:

```bash
cd bruno

# Run only Django Core Analytics endpoints
npx @usebruno/cli run "01 - Django Core/Analytics" --env "Production (Render)"

# Run AI Gateway QA & Guardrail assertions
npx @usebruno/cli run "02 - AI Agent Gateway/QA & Guardrails" --env "Production (Render)"

# Run Health & Infrastructure probes
npx @usebruno/cli run "02 - AI Agent Gateway/Health & Infrastructure" --env "Production (Render)"
```

### Overriding Secrets via CLI Flags

To supply secrets directly in CI/CD pipelines without `.env` files:

```bash
cd bruno

npx @usebruno/cli run --env "Production (Render)" \
  --env-var internal_secret="$DJANGO_INTERNAL_SECRET" \
  --env-var staff_token="$STAFF_JWT_TOKEN" \
  --env-var non_staff_token="$NON_STAFF_JWT_TOKEN"
```

### Generating Test Reports

Export results in JUnit XML (for CI test runners) or HTML:

```bash
cd bruno

# Generate JUnit XML report
npx @usebruno/cli run --env "Production (Render)" --reporter-junit results.xml

# Generate HTML report
npx @usebruno/cli run --env "Production (Render)" --reporter-html report.html
```

---

## Postman Historical Archive

The `bruno/postman_backup/` directory contains the verbatim JSON exports of all original Postman collections and environments before the migration. These files are preserved for historical audit trails, backward compatibility, and reference.
