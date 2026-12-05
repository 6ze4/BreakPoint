# Insecure CORS & Open Storage Rules

Any website or anonymous user can reach your API or data.

## Look for
- `Access-Control-Allow-Origin: *` or reflected origins, especially with credentials.
- Firebase or storage rules such as `allow read, write: if true`.
- Supabase or Postgres tables without Row Level Security; service-role keys in client code.
- Public buckets; databases or debug servers bound to 0.0.0.0 without authentication.

## Recommended fix
Allow-list origins, require authentication in storage rules, enable Row Level Security and keep admin keys server-side.
