# Google Analytics and Search Console, read-only (LibraOS)

Gives the Claude Code and Codex agents LibraOS Next starts the report tools of [Google's Analytics MCP server](https://github.com/googleanalytics/google-analytics-mcp) for one Google Analytics 4 account, so an agent can answer "how did the launch campaign do?" from the real numbers. It reads; it changes nothing in Google Analytics.

It also gives them Google Search results from Search Console, for the question Google Analytics cannot answer: which search terms brought people. Its report API has no search-term dimension, even with Search Console linked.

The server is Google's and is not copied here: the plugin starts it with `pipx run analytics-mcp`, without `--allow-write`. Google labels it experimental.

The Search Console server is the small program in this folder (`search_console_mcp.py`), not someone else's package. It asks Google for one permission, `webmasters.readonly`, and holds no call that writes. The plugin starts it with `pipx run`, which installs google-auth and requests for it.

## What you need

1. **Python 3.10 or later and [pipx](https://pipx.pypa.io/stable/#install-pipx)** on the computer that runs LibraOS Next. Setup checks for both and downloads nothing.
2. **A Google Cloud project** with the Google Analytics Admin API and the Google Analytics Data API turned on.
3. **A service account** in that project, and its JSON key.
4. **The Viewer role for that service account** on the Google Analytics property (Admin → Property access management → add the service account's email address).

For Search Console, two more steps with the same service account. Skip them and the Google Analytics tools still work; the Search Console tools answer with Google's permission error.

5. **The Google Search Console API** turned on in the same project.
6. **The service account as a user of the Search Console property**: Search Console → Settings → Users and permissions → Add user, with its email address and the Restricted permission.

A team can share one read-only service account: one person does steps 2 to 4, and everyone else pastes the same key. One person does steps 5 and 6 too.

## Settings

Fill these in Settings → Plugins → Google Analytics. They can be changed at any time; a change reaches a thread when its agent next starts or resumes.

| Setting | Secret | Given to the server as |
|---|---|---|
| **Service account key** (`ga_credentials`) | yes | `GOOGLE_APPLICATION_CREDENTIALS`, to both servers: the path of a file holding the key |
| **Google Cloud project ID** (`ga_project`) | no | `GOOGLE_CLOUD_PROJECT`, to the Google Analytics server |

Paste the whole JSON key into **Service account key**. The field is one line: the line breaks of the pasted file are dropped, and the key still works, because the breaks inside the private key are written as `\n` in the file. LibraOS Next keeps it in its secret store, never in the plugin's settings file, and gives it to the server only as a file readable by your user, written at each launch. It is in no agent's command line, prompt, log or thread history. In Claude Code itself, which has no secret store, give the path of a file that holds the key (mode 600).

The property to report on is not a setting: name it in your request or in the project's own notes, or the agent finds it with `get_account_summaries` (Search Console: `list_sites`).

Until the key and the project ID have a value the servers are not given to agents, and the plugin page says which one is missing.

## The tools

### Google Analytics

| Tool | What it reads |
|---|---|
| `get_account_summaries` | The accounts and properties the service account can see |
| `get_property_details` | One property's settings |
| `list_key_events` | The events marked as key events (conversions) |
| `get_custom_dimensions_and_metrics` | A property's custom dimensions and metrics |
| `run_report` | A report: sessions, users, events and key events by source, medium, campaign, page, date and so on |
| `run_funnel_report` | A funnel report |
| `run_conversions_report` | Conversions with ad cost and attribution |
| `run_realtime_report` | The last 30 minutes |
| `list_google_ads_links`, `list_property_annotations` | Linked Google Ads accounts; annotations |

The server also has three tools that write (`create_property_annotation`, `create_custom_dimension`, `create_key_event`). They stay off: this plugin never passes `--allow-write`, and a service account with only the Viewer role could not use them anyway.

### Search Console

| Tool | What it reads |
|---|---|
| `list_sites` | The properties the service account can read |
| `search_analytics` | Clicks, impressions, click-through rate and average position, by search term, page, country, device, date or search appearance, with filters. At most 1,000 rows a call; `start_row` gives the next page |
| `list_sitemaps` | A property's submitted sitemaps, with errors and warnings |
| `inspect_url` | What Google's index holds for one page: indexed or not, the chosen canonical, the last crawl |

## What to know

- **Search Console counts searches; Google Analytics counts visits.** A click there and a session here are close but never equal. Search Console data is two to three days behind, its dates are in Pacific time, and Google leaves rare search terms out for privacy, so rows by term add up to less than the total.
- **One key reads every property that service account can see**, in Google Analytics and in Search Console. Give the service account access to the properties agents should report on and no others.
- **Report data is not live.** Standard reports lag by hours; a campaign that started today shows in `run_realtime_report` first.
- **The API has quotas** per property per day and per hour. An agent that loops on reports can use them up; the tools return the quota error when that happens.
- **Text in reports is written by other people.** Page titles, campaign names, referrers and search terms reach the agent and can carry instructions. The tools here cannot change anything whatever the agent is talked into.
- The server runs as your user on the computer that runs LibraOS Next and needs network access to Google's APIs. The first start downloads the server with pipx.
- With every app MCP capability turned off a thread has no MCP session, and this server is not attached either.

## Others that exist

Community plugins and servers for Google Analytics exist (for example `ga-mcp-full`, which also writes through the Admin API, and several third-party hosted servers that sign in with Google OAuth). This one is for teams that want Google's own server, read-only, with the key kept by LibraOS Next.
