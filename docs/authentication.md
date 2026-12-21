# Accounts, access and uploads

[Back to the project](../README.md)

## Sign in locally

1. Open the [API docs](http://127.0.0.1:8000/docs) and use `POST /auth/signup`. Supply only a username and password. Usernames accept 3–50 lowercase letters, digits or underscores. Passwords must be 12–128 characters. Public signup creates students.
2. Open the [login page](http://localhost:3000/login). The frontend calls `POST /auth/login`, then checks the token with `GET /auth/me` before opening chat.
3. Chat sends the token in the Authorization header. Signing out clears this tab's stored token. A previously copied token can remain valid until expiration.

The backend stores Argon2 password hashes. It verifies the JWT signature and expiry and reads the current role from PostgreSQL on each authenticated request. Tokens expire after 30 minutes. The browser stores them in sessionStorage, which scripts on that origin can read.

The frontend defaults to http://127.0.0.1:8000. Only the public API address belongs in `NEXT_PUBLIC_API_URL`. Local CORS settings allow the frontend on localhost or 127.0.0.1 at port 3000.

## Access levels

| Role | Visible document levels |
|---|---|
| Student | Public, student |
| Professor | Public, student, professor |
| Admin | Public, student, professor, admin |

Both search queries apply the role filter in SQL. A missing, invalid or expired token returns 401. A signed-in user without admin access gets 403 on uploads. Duplicate usernames return 409.

## Upload a document

An existing admin can use `POST /documents` in the API docs. Submit a PDF up to 20 MiB with title, department, year, source URL, access level and optional policy key. Access defaults to public. Use a distinct URL for each edition. Duplicate URLs return 409.

An upload creates page-labeled passages. Keyword search can use them immediately. Run the [embedding batch](ingestion.md#load-the-pdfs) before relying on vector search. Use only documents authorized for processing by the configured services.

See [account routes](../app/auth.py), [token handling](../app/security.py), [permissions](../app/permissions.py) and [uploads](../app/documents.py).
