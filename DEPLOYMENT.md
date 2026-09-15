# Skopli deployment

Skopli is configured as two deployments from the same repository:

- Frontend: Vercel, using the `frontend` directory.
- Backend: Render, using `render.yaml`.

## 1. Deploy the backend to Render

1. Push this repository to GitHub, GitLab, or Bitbucket.
2. In Render, create a Blueprint and select the repository.
3. Render will use `render.yaml` to build and start `skopli-backend`.
4. After the service is created, open its Environment settings and set:

   - `FRONTEND_ORIGINS`: the final Vercel URL, for example `https://skopli.vercel.app`
   - `GROQ_API_KEYS`: comma-separated Groq keys
   - `GEMINI_API_KEYS`: comma-separated Gemini keys
   - `EMAIL_ADDRESS`: the mailbox used by Skopli
   - `EMAIL_APP_PASSWORD`: the mailbox provider's app password
   - `IMAP_SERVER`: normally `imap.gmail.com`

   Keep `ENVIRONMENT=production` and `ALLOW_DEMO_USER=false`.

5. Confirm the backend URL responds at `/health`.

## 2. Deploy the frontend to Vercel

1. Import the same repository as a new Vercel project.
2. Set the Vercel Root Directory to `frontend`.
3. Keep the detected Vite framework and build command, or use:

   - Build command: `npm run build`
   - Output directory: `dist`

4. Add this Vercel environment variable:

   - `VITE_API_BASE_URL`: the Render backend URL, for example `https://skopli-backend.onrender.com`

5. Deploy the frontend.
6. Copy the final Vercel URL into Render's `FRONTEND_ORIGINS` and redeploy the backend.

## 3. Verify the connection

1. Open the Vercel URL.
2. Create a new Skopli account.
3. Confirm the dashboard loads without a CORS error.
4. Open Settings and select **Verify mailbox connection**.
5. Run a cycle and confirm the grouped inbox updates.

The Skopli account password is stored only as a password hash in the backend database. The mailbox app password is read from Render's environment variables and is never sent to Vercel or stored in the browser.

## Storage note

The current backend uses SQLite at `backend/data/skopli.db`. Render's local filesystem is not a durable production database unless persistent storage is configured. For reliable production data, migrate the database layer to managed PostgreSQL before scaling or relying on data persistence across redeploys.
