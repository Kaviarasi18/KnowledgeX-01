# Supabase setup

1. Create a Supabase project.
2. In the SQL Editor, run the migration in `migrations/20261222120000_user_workspace.sql`.
3. Copy the project URL and **publishable** key from Project Settings → API Keys into `frontend/.env.local` using `frontend/.env.example` as the template. The publishable/legacy anon key is intended for browser use with RLS. Never use a secret or service-role key in the frontend.
4. Add the local frontend URL (usually `http://localhost:5173`) to Authentication → URL Configuration → Redirect URLs. Choose whether email confirmation is enabled; the UI handles both confirmation and immediate-session flows.
5. Add the same `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` to the backend process environment. The FastAPI service validates each user access token through the Supabase Auth user endpoint and uses that same user token for private Storage requests.

The migration creates user-owned document metadata, conversations, messages, and a private `user-documents` Storage bucket with row-level policies. No service-role key is needed by the application.
