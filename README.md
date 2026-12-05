# SW-Core

Shared backend for Solar Wars: `database`, `dtos`, `repositories`, `services`, `utils`.

Consumed as a git submodule at `core/` by:

- [SW-Economy-Bot](https://github.com/Solar-Wars-Universe/SW-Economy-Bot)
- [SW-Website](https://github.com/Solar-Wars-Universe/SW-Website) (at `backend/core/`)

Consumers put this folder on `sys.path`, so imports stay `from services.x import ...`.
`services` and `utils` are namespace packages: a consumer may add its own modules
(for example Discord views) in a local `services/` or `utils/` folder and they merge.

Schema and stored procedures (`ddl.sql`, `stored_procedures.sql`, migrations) are
not tracked here; they live in Supabase.

## Workflow

```bash
cd core
git checkout main && git pull
# edit, then
git commit -am "..." && git push
cd ..
git add core && git commit -m "chore: bump core"
```

The other consumer picks it up with `git submodule update --remote core`.
