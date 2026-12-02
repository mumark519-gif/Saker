# Saker Code — Web Application

## Public routes

`/`, `/product`, `/features/*`, `/pricing`, `/download`, `/enterprise`, `/security`, `/privacy`, `/terms`, `/documentation`, `/changelog`, `/status`, `/contact`, `/login`, `/signup`

## Authenticated routes (`/app`)

| Route | Role |
|---|---|
| `/app` | Dashboard |
| `/app/chat` | AI conversations |
| `/app/ide/:projectId` | Coding workspace |
| `/app/agents` | Autonomous agents |
| `/app/projects` | Projects |
| `/app/models` | Model registry UI |
| `/app/history` | Conversations + tasks |
| `/app/usage` | Credits + usage |
| `/app/billing` | Plans + checkout boundary |
| `/app/settings` | Account settings |

Legacy `/dashboard`, `/agent`, `/ide/:id` redirect into `/app` where practical.
